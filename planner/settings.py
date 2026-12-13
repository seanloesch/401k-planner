"""Reads and checks the settings file."""
import difflib
import math
import tomllib
from datetime import date, datetime
from types import SimpleNamespace

from planner.errors import InputError
from planner.kinds import Retirement
from planner.match import min_percent, parse_match
from planner.paydays import PERIODS, last_weekday, may_be_paid_last_year, paydays
from planner.tax import Stub, Tax

REQUIRED = object()


# --- Checks: each takes a value and its name, and returns the value to use ---

def number(low=0.0, high=math.inf, above=False, scale=1):
    def check(value, name):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InputError(f"{name} must be a number without quotes, commas, $ or %, got {value!r}")
        if not math.isfinite(value) or value < low or value > high or (above and value == low):
            wanted = f"above {low:g}" if above else f"{low:g} or more"
            raise InputError(f"{name} must be {wanted}{'' if high == math.inf else f' and at most {high:g}'}, got {value}")
        return value / scale
    return check


def whole(low, high):
    def check(value, name):
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise InputError(f"{name} must be a whole number {low}-{high}, got {value!r}")
        return value
    return check


def choice(*options):
    def check(value, name):
        if value not in options:
            raise InputError(f"{name} must be one of {', '.join(options)}; got {value!r}")
        return value
    return check


def flag(value, name):
    if not isinstance(value, bool):
        raise InputError(f"{name} must be true or false, got {value!r}")
    return value


def day(value, name):
    if not isinstance(value, date) or isinstance(value, datetime) or not 2000 <= value.year <= 2100:
        raise InputError(f"{name} must be a date like 2027-01-15, without quotes; got {value!r}")
    return value


def percent(value, name):
    # Nobody means less than 1% by these, so 0.22 is 22% typed as a fraction.
    if isinstance(value, float) and 0 < value < 1:
        raise InputError(f"{name} is a percent: for {value * 100:g}% write {value * 100:g}, not {value}")
    return number(0, 100, scale=100)(value, name)


def missing(value, name, schema):
    """The required settings a section lacks. An unknown one is reported first: it may be one of them misspelled."""
    if not isinstance(value, dict):
        raise InputError(f"{name} must be a section, got {value!r}")
    for key in value:
        if key not in schema:
            close = difflib.get_close_matches(key, schema, 1)
            raise InputError(f"{name}.{key} is not a setting" + (f"; did you mean {close[0]}?" if close else ""))
    return [f"{name}.{key}" for key, (_, default) in schema.items() if default is REQUIRED and key not in value]


def require(absent):
    if absent:
        raise InputError(f"missing required settings: {', '.join(absent)}")


def table(schema):
    """A section: every key known, every required key present, every value checked."""
    def check(value, name):
        require(missing(value, name, schema))
        return {key: checker(value[key], f"{name}.{key}") if key in value else default
                for key, (checker, default) in schema.items()}
    return check


def items(schema):
    def check(value, name):
        if not isinstance(value, list):
            raise InputError(f"{name} must be a list in [ ], got {value!r}")
        return [table(schema)(entry, f"{name}[{i}]") for i, entry in enumerate(value, 1)]
    return check


positive = number(above=True)
yearly_return = number(-100, 1000, above=True, scale=100)
EVENT = {"date": (day, None), "paycheck": (whole(1, 53), None)}
SCHEMA = {
    "pay": {
        "salary": (positive, REQUIRED),
        "frequency": (choice(*PERIODS), REQUIRED),
        "next_payday": (day, None),
        "paychecks_left": (whole(1, 53), None),
        "paid_before_new_year": (flag, False),
        "contributed_so_far": (number(), 0.0),
        "paid_so_far": (number(), None),
        "bonuses": (items({**EVENT, "amount": (positive, REQUIRED)}), []),
        "raises": (items({**EVENT, "salary": (positive, REQUIRED)}), []),
    },
    "plan": {
        "irs_max": (positive, REQUIRED),
        "max_percent": (whole(1, 100), REQUIRED),
        "match": (parse_match, REQUIRED),
        "pay_limit": (positive, REQUIRED),
        "true_up": (choice("none", "year-end", "every-check"), "none"),
        "total_limit": (positive, None),
        "matched_so_far": (number(), 0.0),
        "match_cap": (number(), None),
    },
    "contributions": {
        "type": (choice("roth", "traditional", "best"), None),
        "traditional_so_far": (number(), 0.0),
        "traditional_max": (number(), None),
        "after_tax": (number(), 0.0),
        "after_tax_converted_to_roth": (flag, False),
    },
    "growth": {"yearly_return": (yearly_return, 0.07)},
    "paycheck": {
        "take_home": (number(), REQUIRED),
        "contributed_percent": (percent, REQUIRED),
        "contributed_type": (choice("roth", "traditional"), "roth"),
        "minimum": (number(), 0.0),
    },
    "tax": {
        "rate": (percent, REQUIRED),
        "dollars_at_rate": (number(), None),
        "next_rate": (percent, None),
    },
    "retirement": {
        "tax_rate": (percent, REQUIRED),
        "years_away": (whole(0, 80), REQUIRED),
        "yearly_return": (yearly_return, 0.07),
        "gains_tax_rate": (percent, 0.15),
    },
}
OPTIONAL = ("paycheck", "tax", "retirement")


# --- Building --------------------------------------------------------------

def override(data, assignments):
    """Apply --set section.key=value. Values are read as TOML, or as plain text if that fails."""
    for assignment in assignments:
        name, equals, value = assignment.partition("=")
        section, dot, key = name.strip().partition(".")
        if not (equals and section and dot and key) or "." in key:
            raise InputError(f"--set must look like pay.salary=80000, got '{assignment}'")
        try:
            parsed = tomllib.loads(f"value = {value}")
            value = parsed["value"] if list(parsed) == ["value"] else value
        except tomllib.TOMLDecodeError:
            value = value.strip()
        data.setdefault(section, {})[key] = value
    return data


def paycheck_number(event, name, dates, left, later_is_fine):
    """Turn an event's date or paycheck number into a paycheck number."""
    when, number_ = event["date"], event["paycheck"]
    if (when is None) == (number_ is None):
        raise InputError(f"{name} needs either date or paycheck")
    if number_ is not None:
        if number_ > left:
            raise InputError(f"{name}: paycheck {number_} is outside 1-{left}")
        return number_
    if dates is None:
        raise InputError(f"{name}: use paycheck instead of date, because pay.paychecks_left gives no dates")
    if when in dates:
        return dates.index(when) + 1
    if not dates[0] < when < dates[-1]:
        raise InputError(f"{name}: {when} is outside the paydays left this year, {dates[0]} to {dates[-1]}")
    if later_is_fine:
        return next(n for n, payday in enumerate(dates, 1) if payday > when)
    nearest = min(dates, key=lambda payday: abs(payday - when))
    raise InputError(f"{name}: {when} is not a payday; the nearest is {nearest}")


def build(data):
    """Check raw settings and gather them in one object."""
    for name in data:
        if name not in SCHEMA:
            close = difflib.get_close_matches(name, SCHEMA, 1)
            raise InputError(f"[{name}] is not a section" + (f"; did you mean [{close[0]}]?" if close else ""))
    absent = [key for name, schema in SCHEMA.items() if name in data or name not in OPTIONAL
              for key in missing(data.get(name, {}), name, schema)]
    if not {"next_payday", "paychecks_left"} & set(data.get("pay", ())):
        absent.append("pay.next_payday or pay.paychecks_left")
    require(absent)
    found = {name: None if name in OPTIONAL and name not in data else table(schema)(data.get(name, {}), name)
             for name, schema in SCHEMA.items()}
    s = SimpleNamespace(**found["pay"], **found["plan"], **found["contributions"], **found["growth"],
                        stub=None, tax=None, retirement=None, dates=None, following_payday=None)
    s.periods = PERIODS[s.frequency]
    s.tiers, s.rate_known = s.match

    if (s.next_payday is None) == (s.paychecks_left is None):
        raise InputError("pay needs either next_payday or paychecks_left")
    if s.next_payday:
        s.dates, s.following_payday = paydays(s.next_payday, s.frequency)
        if s.paid_before_new_year and may_be_paid_last_year(s.next_payday):
            raise InputError(f"pay.next_payday {s.next_payday} is paid in December, so it counts toward last year; "
                             "use the payday after it")
        if s.paid_before_new_year and may_be_paid_last_year(s.following_payday):
            s.dates.append(last_weekday(s.next_payday.year))
            s.following_payday = None
    elif s.paychecks_left > s.periods + 1:
        raise InputError(f"pay.paychecks_left must be 1-{s.periods + 1} when paid {s.frequency}")
    s.left = len(s.dates) if s.dates else s.paychecks_left
    s.bonuses = [(paycheck_number(b, f"pay.bonuses[{i}]", s.dates, s.left, False), b["amount"])
                 for i, b in enumerate(s.bonuses, 1)]
    s.raises = [(paycheck_number(r, f"pay.raises[{i}]", s.dates, s.left, True), r["salary"])
                for i, r in enumerate(s.raises, 1)]
    if len({n for n, _ in s.raises}) < len(s.raises):
        raise InputError("pay.raises has two raises starting on the same paycheck")

    if found["tax"]:
        rate, top, below = found["tax"].values()
        if (top is None) != (below is None):
            raise InputError("tax.dollars_at_rate and tax.next_rate go together")
        if below is not None and below > rate:
            raise InputError("tax.next_rate is the bracket below, so it cannot be more than tax.rate")
        s.tax = Tax(rate) if top is None else Tax(rate, top, below)
    if found["paycheck"]:
        s.stub = Stub(**found["paycheck"])
    if found["retirement"]:
        s.retirement = Retirement(**found["retirement"])

    for problem, message in (
        (min_percent(s.tiers) > s.max_percent,
         f"the match needs {min_percent(s.tiers)}% but plan.max_percent is {s.max_percent}"),
        (s.after_tax and s.total_limit is None, "contributions.after_tax needs plan.total_limit"),
        (s.after_tax and not s.rate_known,
         'contributions.after_tax needs the match rate: write plan.match in cents, such as "100c:5%", not "5%"'),
        (s.match_cap is not None and not s.rate_known,
         'plan.match_cap needs the match rate: write plan.match in cents, such as "100c:5%", not "5%"'),
        (s.traditional_so_far > s.contributed_so_far,
         "contributions.traditional_so_far is more than pay.contributed_so_far"),
        (s.type == "best" and not (s.tax and s.retirement),
         'contributions.type = "best" needs [tax] and [retirement]'),
        (s.stub and not s.tax, "[paycheck] needs [tax]"),
        (s.stub and s.stub.take_home + s.stub.contributed_percent * s.salary / s.periods > s.salary / s.periods,
         "paycheck.take_home plus your contribution is more than one paycheck of pay.salary"),
    ):
        if problem:
            raise InputError(message)
    return s


def load(path, assignments=()):
    try:
        with open(path, "rb") as f:
            raw = f.read()
        # Notepad and PowerShell save UTF-16, or UTF-8 with a byte order mark.
        data = tomllib.loads(raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"))
    except OSError as problem:
        raise InputError(f"cannot read settings file {path}: {problem.strerror}") from None
    except UnicodeDecodeError:
        raise InputError(f"settings file {path} is not text this tool can read; save it as UTF-8") from None
    except tomllib.TOMLDecodeError as problem:
        raise InputError(f"settings file {path} is not valid TOML: {' '.join(str(problem).split())}. Numbers are "
                         'plain, such as 85000 and 22, and words go in "straight quotes"') from None
    return build(override(data, assignments))
