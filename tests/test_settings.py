from datetime import date
from pathlib import Path

import pytest

from helpers import RETIREMENT, TAX, data, settings
from planner.errors import InputError
from planner.settings import build, load, override
from planner.tax import Stub, Tax

STUB = {**TAX, "paycheck.take_home": 4000, "paycheck.contributed_percent": 5}
PAYDAY = {"pay.next_payday": date(2027, 1, 15), "pay.paychecks_left": None}
EXAMPLE = Path(__file__).resolve().parents[1] / "example.toml"


def rejects(changes, *words):
    with pytest.raises(InputError) as problem:
        settings(changes)
    for word in words:
        assert word in str(problem.value)
    assert "\n" not in str(problem.value)


# Defaults and reading

def test_defaults():
    s = settings()
    assert (s.left, s.periods, s.contributed_so_far, s.true_up, s.yearly_return) == (26, 26, 0, "none", 0.07)
    assert s.tax is s.stub is s.retirement is s.type is s.dates is None


def test_percents_become_fractions():
    s = settings({**STUB, "growth.yearly_return": -10, "paycheck.minimum": 900, "paycheck.contributed_type": "traditional"})
    assert (s.yearly_return, s.tax, s.stub) == (-0.10, Tax(0.22, 6375, 0.12), Stub(4000, 0.05, "traditional", 900))
    assert settings({"tax.rate": 22}).tax == Tax(0.22)


@pytest.mark.parametrize("name", [
    "pay.salary", "pay.frequency", "plan.irs_max", "plan.max_percent", "plan.match", "plan.pay_limit"])
def test_required_settings(name):
    rejects({name: None}, name, "missing")


def test_missing_settings_are_reported_together():
    with pytest.raises(InputError) as problem:
        build({"pay": {"frequency": "monthly"}, "tax": {}})
    assert str(problem.value) == ("missing required settings: pay.salary, plan.irs_max, plan.max_percent, plan.match, "
                                  "plan.pay_limit, tax.rate, pay.next_payday or pay.paychecks_left")
    rejects({"pay.salry": 5, "pay.salary": None}, "pay.salry is not a setting")  # the misspelling explains the gap


@pytest.mark.parametrize("name", ["tax.rate", "tax.next_rate", "paycheck.contributed_percent", "retirement.tax_rate",
                                  "retirement.gains_tax_rate"])
def test_a_percent_typed_as_a_fraction(name):
    rejects({**STUB, **RETIREMENT, name: 0.07}, name, "write 7, not 0.07")


def test_percents_that_can_be_below_one():
    s = settings({**STUB, **RETIREMENT, "growth.yearly_return": 0.5, "retirement.yearly_return": -0.5, "tax.next_rate": 0,
                  "paycheck.contributed_percent": 1, "retirement.gains_tax_rate": 0})
    assert (s.yearly_return, s.retirement.yearly_return, s.tax.next_rate) == (0.005, -0.005, 0)
    assert (s.stub.contributed_percent, s.retirement.gains_tax_rate) == (0.01, 0)


@pytest.mark.parametrize("section, name", [("tax", "rate"), ("paycheck", "take_home"),
                                           ("paycheck", "contributed_percent"), ("retirement", "tax_rate"),
                                           ("retirement", "years_away")])
def test_required_once_a_section_is_used(section, name):
    rejects({**STUB, **RETIREMENT, f"{section}.{name}": None}, f"{section}.{name}", "missing")


@pytest.mark.parametrize("name, hint", [
    ("pay.salry", "salary"), ("pay.contributed", "contributed_so_far"), ("plan.maxpercent", "max_percent"),
    ("tax.dollars_at", "dollars_at_rate"), ("contributions.kind", ""), ("tax.state", "")])
def test_unknown_settings(name, hint):
    rejects({**TAX, name: 5}, name, "is not a setting", hint)


def test_unknown_section():
    with pytest.raises(InputError, match=r"\[plans\] is not a section; did you mean \[plan\]"):
        build({**data(), "plans": {}})
    with pytest.raises(InputError, match="pay must be a section"):
        build({**data(), "pay": 5})


@pytest.mark.parametrize("name, value", [
    ("pay.salary", 0), ("pay.salary", -1), ("pay.salary", "100000"), ("pay.salary", True), ("pay.salary", float("nan")),
    ("pay.salary", float("inf")), ("pay.frequency", "daily"), ("pay.frequency", 26), ("pay.paychecks_left", 0),
    ("pay.paychecks_left", 28), ("pay.paychecks_left", 5.0), ("pay.paychecks_left", True),
    ("pay.contributed_so_far", -5), ("pay.bonuses", 5), ("pay.bonuses", [5]), ("pay.raises", {"paycheck": 1}),
    ("plan.irs_max", 0), ("plan.max_percent", 0), ("plan.max_percent", 101), ("plan.max_percent", 7.5),
    ("plan.max_percent", 4), ("plan.match", "100x5"), ("plan.match", 5.5), ("plan.match", True), ("plan.match", ""),
    ("plan.pay_limit", 0), ("plan.true_up", "yes"), ("contributions.type", "Roth"), ("contributions.after_tax", -1),
    ("plan.match_cap", -1), ("plan.match_cap", "3000"), ("contributions.traditional_max", -1),
    ("contributions.traditional_max", "24500"), ("pay.paid_so_far", -1), ("pay.paid_so_far", True),
    ("contributions.after_tax_converted_to_roth", "yes"), ("growth.yearly_return", -100),
    ("growth.yearly_return", 1001), ("tax.rate", 101), ("tax.rate", "22%"), ("tax.next_rate", 23),
    ("tax.dollars_at_rate", -1), ("paycheck.take_home", -1), ("paycheck.take_home", 5500),
    ("paycheck.contributed_percent", 101), ("paycheck.contributed_type", "best"), ("paycheck.minimum", -1), ("retirement.tax_rate", 101), ("retirement.years_away", -1),
    ("retirement.years_away", 81), ("retirement.years_away", 2.5), ("retirement.gains_tax_rate", -1)])
def test_bad_values(name, value):
    rejects({**STUB, **RETIREMENT, name: value}, *([] if value == 4 else [name]))


@pytest.mark.parametrize("name, value, expected", [
    ("pay.salary", 0.01, 0.01), ("pay.paychecks_left", 27, 27), ("plan.max_percent", 5, 5), ("plan.max_percent", 100, 100),
    ("growth.yearly_return", 0, 0)])
def test_values_on_the_edge_are_fine(name, value, expected):
    s = settings({name: value})
    found = {"pay.salary": s.salary, "pay.paychecks_left": s.left, "plan.max_percent": s.max_percent,
             "growth.yearly_return": s.yearly_return}
    assert found[name] == expected


# Settings that depend on each other

@pytest.mark.parametrize("changes, words", [
    ({"pay.paychecks_left": None}, ["missing", "pay.next_payday or pay.paychecks_left"]),
    ({"pay.next_payday": date(2027, 1, 15)}, ["either next_payday or paychecks_left"]),
    ({"pay.frequency": "monthly", "pay.paychecks_left": 14}, ["1-13", "monthly"]),
    ({"contributions.after_tax": 100}, ["total_limit"]),
    ({"contributions.after_tax": 100, "plan.total_limit": 75000, "plan.match": "5%"}, ["after_tax needs the match rate", "100c:5%"]),
    ({"plan.match_cap": 3000, "plan.match": "5%"}, ["match_cap needs the match rate", "100c:5%"]),
    ({"contributions.traditional_so_far": 100}, ["traditional_so_far"]),
    ({"contributions.type": "best"}, ["[tax]", "[retirement]"]),
    ({**TAX, "contributions.type": "best"}, ["[retirement]"]),
    ({**STUB, "tax.rate": None, "tax.next_rate": None, "tax.dollars_at_rate": None}, ["missing", "tax.rate"]),
    ({"paycheck.take_home": 4000, "paycheck.contributed_percent": 5}, ["[paycheck] needs [tax]"]),
    ({"tax.rate": 22, "tax.next_rate": 12}, ["go together"]), ({"tax.rate": 22, "tax.dollars_at_rate": 1}, ["go together"])])
def test_combinations(changes, words):
    rejects(changes, *words)


# Bonuses and raises

def test_events_by_paycheck_number():
    s = settings({"pay.bonuses": [{"paycheck": 5, "amount": 100}], "pay.raises": [{"paycheck": 26, "salary": 9}]})
    assert (s.bonuses, s.raises) == ([(5, 100)], [(26, 9)])


def test_events_by_date():
    s = settings({**PAYDAY, "pay.bonuses": [{"date": date(2027, 1, 15), "amount": 1}, {"date": date(2027, 12, 31), "amount": 2}],
                  "pay.raises": [{"date": date(2027, 7, 1), "salary": 9}, {"date": date(2027, 7, 16), "salary": 8}]})
    assert s.bonuses == [(1, 1), (26, 2)]
    assert s.raises == [(13, 9), (14, 8)]  # July 1 takes effect on the July 2 payday


@pytest.mark.parametrize("name, event, words", [
    ("bonuses", {"amount": 5}, ["either date or paycheck"]),
    ("bonuses", {"date": date(2027, 1, 15), "paycheck": 1, "amount": 5}, ["either date or paycheck"]),
    ("bonuses", {"paycheck": 27, "amount": 5}, ["outside 1-26"]),
    ("bonuses", {"paycheck": 0, "amount": 5}, ["paycheck"]), ("bonuses", {"paycheck": 1, "amount": 0}, ["amount"]),
    ("bonuses", {"paycheck": 1}, ["amount", "missing"]), ("raises", {"paycheck": 1, "salary": 0}, ["salary"]),
    ("bonuses", {"date": date(2027, 3, 10), "amount": 5}, ["not a payday", "2027-03-12"]),
    ("bonuses", {"date": date(2026, 12, 1), "amount": 5}, ["outside the paydays"]),
    ("raises", {"date": date(2028, 2, 1), "salary": 5}, ["outside the paydays"]),
    ("raises", {"date": "2027-07-01", "salary": 5}, ["without quotes"])])
def test_bad_events(name, event, words):
    rejects({**PAYDAY, f"pay.{name}": [event]}, f"pay.{name}[1]", *words)


def test_dates_need_paydays():
    rejects({"pay.bonuses": [{"date": date(2027, 3, 12), "amount": 5}]}, "use paycheck instead of date")


def test_two_raises_on_one_paycheck():
    rejects({"pay.raises": [{"paycheck": 5, "salary": 90000}, {"paycheck": 5, "salary": 80000}]}, "two raises")
    rejects({**PAYDAY, "pay.raises": [{"date": date(2027, 7, 1), "salary": 9}, {"date": date(2027, 7, 2), "salary": 8}]},
            "two raises")


# --set

@pytest.mark.parametrize("assignment, section, key, value", [
    ("pay.salary=80000", "pay", "salary", 80000), ("pay.salary = 80000.5", "pay", "salary", 80000.5),
    ("pay.frequency=weekly", "pay", "frequency", "weekly"), ('pay.frequency="weekly"', "pay", "frequency", "weekly"),
    ("pay.next_payday=2027-01-15", "pay", "next_payday", date(2027, 1, 15)),
    ("plan.match=100c:3%+50c:2%", "plan", "match", "100c:3%+50c:2%"), ("plan.match=5%", "plan", "match", "5%"),
    ("contributions.after_tax_converted_to_roth=true", "contributions", "after_tax_converted_to_roth", True),
    ("growth.yearly_return=-20", "growth", "yearly_return", -20),
    ("pay.bonuses=[{paycheck=2, amount=5}]", "pay", "bonuses", [{"paycheck": 2, "amount": 5}]),
    ("plan.match=a=b", "plan", "match", "a=b")])
def test_override(assignment, section, key, value):
    assert override(data(), [assignment])[section][key] == value


def test_last_override_wins():
    assert override({}, ["tax.rate=4", "tax.rate=5"]) == {"tax": {"rate": 5}}


def test_override_cannot_slip_in_a_second_setting():
    assert override({}, ["pay.salary=1\nother=2"]) == {"pay": {"salary": "1\nother=2"}}


@pytest.mark.parametrize("assignment", ["", "pay", "pay.salary", "salary=5", "=5", "pay.=5", ".salary=5", "pay.salary.x=5"])
def test_bad_override(assignment):
    with pytest.raises(InputError, match="--set"):
        override(data(), [assignment])


# Files

def test_load(tmp_path):
    mine = tmp_path / "my-plan.toml"
    mine.write_text('[pay]\nsalary = 50000\nfrequency = "monthly"\npaychecks_left = 3\n'
                    '[plan]\nirs_max = 25500\npay_limit = 375000\nmax_percent = 50\nmatch = "none"\n')
    assert (load(mine).salary, load(mine, ["pay.salary=60000"]).salary) == (50000, 60000)


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"])
def test_files_saved_by_notepad_or_powershell(tmp_path, encoding):
    path = tmp_path / "x.toml"
    mark = {"utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(encoding, b"")
    path.write_bytes(mark + (EXAMPLE.read_text(encoding="ascii").replace("\n", "\r\n")).encode(encoding))
    assert vars(load(path)) == vars(load(EXAMPLE))


@pytest.mark.parametrize("line", [
    "salary = 85,000", "salary = $85000  # a year", "salary = 85k", "max_percent = 50%", "frequency = biweekly",
    "match = 100c:3%+50c:2%  # cents", "frequency = \u201cbiweekly\u201d", "next_payday = 2027-Jan-15",
    "after_tax_converted_to_roth = yes", "true_up = true\ntrue_up = true"])
def test_syntax_errors_name_the_line_and_never_suggest_a_wrong_fix(tmp_path, line):
    path = tmp_path / "x.toml"
    path.write_text(f"[pay]\n{line}\n", encoding="utf-8")
    with pytest.raises(InputError) as problem:
        load(path)
    message = str(problem.value)
    assert "not valid TOML" in message and f"at line {2 + line.count(chr(10))}," in message and "\n" not in message
    assert message.endswith('Numbers are plain, such as 85000 and 22, and words go in "straight quotes"')
    assert ": write " not in message and "with quotes" not in message


@pytest.mark.parametrize("content, words", [
    (b"[pay\n", "not valid TOML"), (b"a = 1\na = 2\n", "not valid TOML"), (b"\xff\xfe\x00", "save it as UTF-8"),
    (b"a = \xff\n", "save it as UTF-8"), (None, "cannot read")])
def test_unreadable_files(tmp_path, content, words):
    path = tmp_path / "x.toml"
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(InputError, match=words) as problem:
        load(path)
    assert "\n" not in str(problem.value)
