"""Plan 401(k) elections for the most profit: employer match plus investment growth."""
import argparse
import json
import math
import re
import sys
from itertools import groupby

PERIODS = {"weekly": 52, "biweekly": 26, "semimonthly": 24, "monthly": 12}
EPS = 1e-6


class InputError(ValueError):
    """A problem with what the user entered."""


# --- Calculation -----------------------------------------------------------

def build_paychecks(income, periods, left, bonuses=(), raises=()):
    """Gross amount of each remaining paycheck. Bonus and raise positions start at 1."""
    for name, items in (("bonus", bonuses), ("raise", raises)):
        for n, _ in items:
            if not 1 <= n <= left:
                raise InputError(f"--{name} paycheck {n} is outside 1-{left}")
    pays = [income / periods] * left
    for n, salary in sorted(raises, key=lambda item: item[0]):
        pays[n - 1:] = [salary / periods] * (left - n + 1)
    for n, amount in bonuses:
        pays[n - 1] += amount
    return pays


def min_percent(tiers):
    return sum(width for width, _ in tiers)


def tier_rate(percent, tiers):
    """Match rate on the 1% of pay that starts at `percent`."""
    for width, rate in tiers:
        if percent < width:
            return rate
        percent -= width
    return 0.0


def allocate(pays, room, max_pct, priority):
    """Hand out 1% slices of paychecks in priority order while they fit in `room`.

    priority(check_index, percent) returns a sort key; the lowest goes first.
    """
    slots = sorted(((i, p) for i in range(len(pays)) for p in range(max_pct)),
                   key=lambda slot: priority(*slot))
    percents = [0] * len(pays)
    for i, p in slots:
        cost = pays[i] / 100
        if p == percents[i] and cost <= room + EPS:
            percents[i] += 1
            room -= cost
    return percents


def growth_factors(count, periods, annual_return):
    """What $1 invested at each remaining paycheck is worth at the last one."""
    return [(1 + annual_return) ** ((count - 1 - i) / periods) for i in range(count)]


def schedules(pays, room, max_pct, tiers, true_up, factors):
    """The recommended percents, and two alternatives to compare against."""
    def earliest(i, p):
        return (i, p)

    def most_profit(i, p):
        # Year-end value of $1 put here: the dollar plus its match, both grown.
        return (-(1 + tier_rate(p, tiers)) * factors[i], i, p)

    def level(i, p):
        return (p, i)

    # An every-check true-up pays the match whatever the timing, so only growth matters.
    match_depends_on_timing = tiers and true_up != "every-check"
    return {
        "recommended": allocate(pays, room, max_pct, most_profit if match_depends_on_timing else earliest),
        "maximum then zero": allocate(pays, room, max_pct, earliest),
        "even": allocate(pays, room, max_pct, level),
    }


def match_for(pay, contribution, tiers):
    """Match on `contribution` when the formula is applied to `pay` as one period."""
    total = 0.0
    for width, rate in tiers:
        matched = min(contribution, pay * width / 100)
        total += matched * rate
        contribution -= matched
    return total


def compute_match(pays, contributions, tiers, true_up):
    """Return (match paid with each paycheck, true-up paid after year-end)."""
    if true_up == "every-check":
        paid, total, pay_so_far, put_in = [], 0.0, 0.0, 0.0
        for pay, contribution in zip(pays, contributions):
            pay_so_far += pay
            put_in += contribution
            due = max(0.0, match_for(pay_so_far, put_in, tiers) - total)
            paid.append(due)
            total += due
        return paid, 0.0
    paid = [match_for(pay, c, tiers) for pay, c in zip(pays, contributions)]
    if true_up == "year-end":
        return paid, max(0.0, match_for(sum(pays), sum(contributions), tiers) - sum(paid))
    return paid, 0.0


def full_match_checks(pays, contributions, tiers, true_up):
    """How many paychecks earn the whole match when they are paid."""
    need = min_percent(tiers) / 100
    count, pay_so_far, put_in = 0, 0.0, 0.0
    for pay, contribution in zip(pays, contributions):
        if true_up == "every-check":
            pay_so_far += pay
            put_in += contribution
        else:
            pay_so_far, put_in = pay, contribution
        count += put_in >= pay_so_far * need - EPS
    return count


def find_warnings(a, pays, contributions):
    found = []
    total_pay, total_in = sum(pays), sum(contributions)
    room = a.irs_max - a.ytd
    if room < -EPS:
        found.append(f"You are ${-room:,.2f} over the IRS maximum. Ask the plan to return "
                     "the excess by April 15 of next year, or it can be taxed twice.")
    elif total_pay * a.max_pct / 100 < room - EPS:
        found.append(f"The IRS maximum is out of reach: even at {a.max_pct}% of every paycheck, "
                     f"${room - total_in:,.2f} of room goes unused.")
    if a.tiers:
        need = min_percent(a.tiers)
        if a.true_up == "every-check":
            short = total_in < total_pay * need / 100 - EPS
        else:
            short = full_match_checks(pays, contributions, a.tiers, a.true_up) < len(pays)
        if short and total_pay * need / 100 <= room:
            found.append("Some match is skipped on purpose: at this assumed return, investing "
                         "earlier is worth more than the match.")
        elif short:
            found.append(f"Not enough room is left to contribute {need}% of every paycheck, "
                         "so part of the match is lost.")
        if a.true_up == "year-end":
            found.append("A year-end true-up may be paid only if you are still employed then. "
                         "This schedule does not rely on it, even if stopping early shows "
                         "slightly more profit.")
        if a.true_up != "none" and a.ytd > 0:
            found.append("True-up figures cover the remaining paychecks only; contributions "
                         "already made are not credited toward the match.")
    return found


def build_plan(a):
    periods = PERIODS[a.frequency]
    pays = build_paychecks(a.income, periods, a.left, a.bonus, a.raises)
    factors = growth_factors(a.left, periods, a.annual_return / 100)
    options = schedules(pays, max(0.0, a.irs_max - a.ytd), a.max_pct, a.tiers, a.true_up,
                        factors)

    comparison = []
    for name, percents in options.items():
        put_in = [pay * p / 100 for pay, p in zip(pays, percents)]
        paid, after = compute_match(pays, put_in, a.tiers, a.true_up)
        match = sum(paid) + after
        invested = [c + m for c, m in zip(put_in, paid)] if a.rate_known else put_in
        growth = sum(x * (factor - 1) for x, factor in zip(invested, factors))
        comparison.append({
            "schedule": name,
            "contributed": round(sum(put_in), 2),
            "match": round(sum(paid), 2) if a.rate_known else None,
            "true_up_after_year_end": round(after, 2) if a.rate_known else None,
            "full_match_paychecks":
                full_match_checks(pays, put_in, a.tiers, a.true_up) if a.tiers else None,
            "growth_by_year_end": round(growth, 2),
            "profit": round(match + growth, 2) if a.rate_known else None,
        })

    percents = options["recommended"]
    contributions = [pay * p / 100 for pay, p in zip(pays, percents)]
    paid, _ = compute_match(pays, contributions, a.tiers, a.true_up)
    rows, running = [], a.ytd
    for i, (pay, pct, put_in, match) in enumerate(zip(pays, percents, contributions, paid), 1):
        running += put_in
        rows.append({"paycheck": i, "gross": round(pay, 2), "percent": pct,
                     "contribution": round(put_in, 2),
                     "match": round(match, 2) if a.rate_known else None,
                     "total_for_year": round(running, 2), "gross_left": round(pay - put_in, 2)})
    elections, start = [], 1
    for pct, group in groupby(percents):
        size = len(list(group))
        elections.append({"first": start, "last": start + size - 1, "percent": pct})
        start += size
    return {"irs_max": a.irs_max, "already_contributed": a.ytd,
            "unused_room": round(max(0.0, a.irs_max - running), 2), "true_up": a.true_up,
            "annual_return_percent": a.annual_return, "elections": elections,
            "paychecks": rows, "comparison": comparison,
            "warnings": find_warnings(a, pays, contributions)}


# --- Output ----------------------------------------------------------------

def money(value):
    return "unknown" if value is None else f"{value:,.2f}"


def table(headers, rows):
    widths = [max(len(str(row[i])) for row in [headers] + rows) for i in range(len(headers))]
    return ["  ".join(str(cell).rjust(width) for cell, width in zip(row, widths))
            for row in [headers] + rows]


def render(plan):
    lines = [f"IRS maximum ${plan['irs_max']:,.2f}, already contributed "
             f"${plan['already_contributed']:,.2f}", "", "Set your contribution to:"]
    for e in plan["elections"]:
        span = (f"Paycheck {e['first']}" if e["first"] == e["last"]
                else f"Paychecks {e['first']}-{e['last']}")
        lines.append(f"  {span}: {e['percent']}%")
    lines += [f"Room left unused: ${plan['unused_room']:,.2f}", ""]
    lines += table(["#", "Gross", "Pct", "You", "Match", "Year total", "Gross left"],
                   [[r["paycheck"], money(r["gross"]), f"{r['percent']}%", money(r["contribution"]),
                     money(r["match"]), money(r["total_for_year"]), money(r["gross_left"])]
                    for r in plan["paychecks"]])
    lines += ["Gross left is before taxes and other deductions.", "",
              f"Compared with other schedules ({plan['annual_return_percent']:g}% yearly return assumed):"]
    count = len(plan["paychecks"])
    lines += table(["Schedule", "You", "Match", "Later true-up", "Full-match checks", "Growth*",
                    "Profit*"],
                   [[c["schedule"], money(c["contributed"]), money(c["match"]),
                     money(c["true_up_after_year_end"]),
                     "-" if c["full_match_paychecks"] is None
                     else f"{c['full_match_paychecks']}/{count}",
                     money(c["growth_by_year_end"]), money(c["profit"])] for c in plan["comparison"]])
    lines.append("* Estimated at the last paycheck of the year. Growth covers your contributions and "
                 "the match, if its rate is known. Profit is match plus growth.")
    if plan["warnings"]:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in plan["warnings"]]
    return "\n".join(lines)


# --- Command line ----------------------------------------------------------

def number(text):
    try:
        value = float(text.replace(",", "").replace("$", ""))
    except ValueError:
        raise InputError(f"'{text}' is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise InputError(f"'{text}' must be zero or more")
    return value


def whole(text, low, high, name):
    try:
        value = int(text)
    except ValueError:
        raise InputError(f"{name} must be a whole number, got '{text}'") from None
    if not low <= value <= high:
        raise InputError(f"{name} must be {low}-{high}, got {value}")
    return value


def parse_match(text):
    """Return (tiers, rate_known). Each tier is (percent of pay, match rate)."""
    text = text.replace(" ", "").lower()
    if text == "none":
        return [], True
    if re.fullmatch(r"\d+%?", text):
        return [(whole(text.rstrip("%"), 1, 100, "--match percent"), 1.0)], False
    tiers = []
    for part in text.split("+"):
        found = re.fullmatch(r"(\d+(?:\.\d+)?)c:(\d+)%", part)
        if not found:
            raise InputError(f"--match must look like 100c:3%+50c:2%, 5%, or none; got '{text}'")
        cents, width = found.groups()
        tiers.append((whole(width, 1, 100, "--match percent of pay"), float(cents) / 100))
    rates = [rate for _, rate in tiers]
    if min(rates) == 0:
        raise InputError("--match cents must be above zero")
    if rates != sorted(rates, reverse=True):
        raise InputError("--match cents must not rise, for example 100c:3%+50c:2%")
    return tiers, True


def parse_event(text, name):
    position, colon, amount = text.partition(":")
    if not colon:
        raise InputError(f"--{name} must look like 5:20000, got '{text}'")
    return whole(position, 1, 53, f"--{name} paycheck"), number(amount)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"error: {message}\n")


def make_parser():
    p = Parser(prog="k401.py", allow_abbrev=False, description=__doc__,
               epilog="Example: python k401.py --income 150000 --frequency biweekly --left 26 "
                      "--irs-max 24500 --max-pct 75 --match 100c:5%")
    p.add_argument("--income", required=True, help="yearly base salary, without bonuses")
    p.add_argument("--frequency", required=True, choices=PERIODS, help="how often you are paid")
    p.add_argument("--left", required=True,
                   help="pay dates left this calendar year that a change can still reach "
                        "(changes often take 1-2 paychecks)")
    p.add_argument("--irs-max", required=True,
                   help="IRS maximum for your own contributions this year, including any "
                        "catch-up amount you qualify for")
    p.add_argument("--max-pct", required=True,
                   help="plan maximum percent per paycheck, or lower if you need more take-home pay")
    p.add_argument("--match", required=True,
                   help="cents your employer adds per dollar, then the percent of pay it covers: "
                        "100c:3%%+50c:2%% is 100 cents on the dollar for the first 3%% of pay, "
                        "then 50 cents for the next 2%%. Use 5%% if you only know the minimum "
                        "for full match, or none")
    p.add_argument("--ytd", default="0",
                   help="your contributions so far this year at all employers, pre-tax plus Roth, "
                        "including paychecks already locked in (default 0)")
    p.add_argument("--true-up", default="none", choices=["none", "year-end", "every-check"],
                   help="whether the plan repays missed match (default none)")
    p.add_argument("--bonus", action="append", default=[], metavar="N:AMOUNT",
                   help="extra pay in the Nth remaining paycheck; repeatable")
    p.add_argument("--raise", action="append", default=[], dest="raises", metavar="N:SALARY",
                   help="new yearly salary from the Nth remaining paycheck; repeatable")
    p.add_argument("--return", default="7", dest="annual_return",
                   help="assumed yearly return in percent, for the comparison (default 7)")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    return p


def parse_args(argv):
    a = make_parser().parse_args(argv)
    a.income = number(a.income)
    if a.income == 0:
        raise InputError("--income must be above zero")
    a.left = whole(a.left, 1, PERIODS[a.frequency] + 1, "--left")
    a.max_pct = whole(a.max_pct, 1, 100, "--max-pct")
    a.ytd = number(a.ytd)
    a.irs_max = number(a.irs_max)
    if a.irs_max == 0:
        raise InputError("--irs-max must be above zero")
    a.annual_return = number(a.annual_return)
    a.tiers, a.rate_known = parse_match(a.match)
    if min_percent(a.tiers) > a.max_pct:
        raise InputError(f"the match needs {min_percent(a.tiers)}% but --max-pct is {a.max_pct}%")
    a.bonus = [parse_event(text, "bonus") for text in a.bonus]
    a.raises = [parse_event(text, "raise") for text in a.raises]
    if any(salary == 0 for _, salary in a.raises):
        raise InputError("--raise salary must be above zero")
    return a


def main(argv=None):
    try:
        args = parse_args(argv)
        plan = build_plan(args)
    except InputError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(plan, indent=2) if args.json else render(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
