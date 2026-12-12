import itertools
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from types import SimpleNamespace  # noqa: E402
from k401 import cli, errors, match, paydays, plan as planner, report, schedule  # noqa: E402

k401 = SimpleNamespace(**{k: v for m in (cli, errors, match, paydays, planner, report, schedule) for k, v in vars(m).items() if k[0] != "_"})

BASE = {"--income": "150000", "--frequency": "biweekly", "--left": "26", "--max-pct": "75",
        "--match": "100c:5%", "--irs-max": "24500"}


def argv(*extra, **changes):
    options = dict(BASE, **{"--" + k.replace("_", "-"): str(v) for k, v in changes.items()})
    return [part for pair in options.items() for part in pair] + list(extra)


def plan(*extra, **changes):
    return k401.build_plan(k401.parse_args(argv(*extra, **changes)))


def runs(result):
    return [(e["percent"], e["last"] - e["first"] + 1) for e in result["elections"]]


def row(result, name):
    return next(c for c in result["comparison"] if c["schedule"] == name)


# Schedules

def test_flat_pay_reference():
    result = plan()
    best = row(result, "recommended")
    assert runs(result) == [(75, 4), (19, 1), (5, 21)]
    assert (best["contributed"], best["match"]) == (24461.54, 7500.00)
    assert row(result, "maximum then zero")["match"] == 1730.77
    assert row(result, "even")["match"] == 7500.00


def test_bonus_and_raise_reference():
    result = plan("--bonus", "5:20000", "--raise", "14:165000")
    best = row(result, "recommended")
    assert runs(result) == [(75, 3), (65, 1), (5, 22)]
    assert (best["contributed"], best["match"]) == (24451.92, 8875.00)


def test_no_match_goes_to_zero_after_limit():
    result = plan(match="none")
    assert runs(result) == [(75, 5), (49, 1), (0, 20)]


def test_every_check_true_up_drops_minimum_and_keeps_match():
    result = plan("--true-up", "every-check")
    assert runs(result)[-1][0] == 0
    assert row(result, "recommended")["match"] == 7500.00


def test_year_end_true_up_keeps_minimum():
    result = plan("--true-up", "year-end")
    assert min(p["percent"] for p in result["paychecks"]) == 5
    assert row(result, "recommended")["true_up_after_year_end"] == 0
    assert row(result, "maximum then zero")["true_up_after_year_end"] == 5769.23


def test_scarce_room_fills_the_richer_tier_everywhere_first():
    result = plan(match="100c:3%+50c:2%", ytd=20000)  # 4,500 of room is 3% of pay
    assert {p["percent"] for p in result["paychecks"]} == {3}


def test_unknown_match_rate_reports_paychecks_not_dollars():
    result = plan(match="5")
    best = row(result, "recommended")
    assert runs(result) == runs(plan())
    assert best["match"] is None and best["full_match_paychecks"] == 26
    assert row(result, "maximum then zero")["full_match_paychecks"] == 6


def test_allocation_against_brute_force():
    rng = random.Random(7)
    for _ in range(300):
        n, cap = rng.randint(1, 4), rng.randint(1, 6)
        flat = rng.random() < 0.5
        pays = [5000.0] * n if flat else [rng.choice([4000, 5769.23, 12000, 20000]) for _ in range(n)]
        tiers = [t for t in rng.choice([[], [(3, 1.0)], [(5, 0.5)], [(3, 1.0), (2, 0.5)]])]
        factors = k401.growth_factors(n, 26, rng.choice([0.0, 0.07, 0.2]))
        room = rng.uniform(0, sum(pays) * cap * 0.011)

        def score(percents):
            put_in = [pay * p / 100 for pay, p in zip(pays, percents)]
            match = sum(k401.compute_match(pays, put_in, tiers, "none")[0])
            paid = k401.compute_match(pays, put_in, tiers, "none")[0]
            profit = match + sum((c + m) * (f - 1) for c, m, f in zip(put_in, paid, factors))
            return round(profit, 4), round(sum(put_in), 4)

        got = k401.schedules(pays, room, cap, tiers, "none", factors)["recommended"]
        options = [s for s in itertools.product(range(cap + 1), repeat=n)
                   if sum(pay * p / 100 for pay, p in zip(pays, s)) <= room + 1e-6]
        assert tuple(got) in options
        best = max(map(score, options))
        if flat:
            assert score(got) == best
        else:
            assert best[0] - score(got)[0] <= 1.5 * max(pays) / 100
        need = k401.min_percent(tiers)
        if need <= cap and sum(pays) * need / 100 <= room:
            assert min(got) >= need


@pytest.mark.parametrize("true_up, in_year, after", [
    ("none", 3400, 0), ("year-end", 3400, 1800), ("every-check", 5200, 0)])
def test_true_up_reference(true_up, in_year, after):
    paid, later = k401.compute_match([5000.0] * 26, [1500.0] * 17 + [0.0] * 9, [(4, 1.0)], true_up)
    assert (round(sum(paid), 2), round(later, 2)) == (in_year, after)


def test_recommended_has_the_most_profit():
    for extra, changes in (([], {}), (["--bonus", "5:20000"], {}), ([], {"match": "none"}),
                           (["--true-up", "every-check"], {}), ([], {"ytd": 20000})):
        result = plan(*extra, **changes)
        profits = [c["profit"] for c in result["comparison"]]
        assert row(result, "recommended")["profit"] == max(profits)


def test_profit_is_match_plus_growth():
    for c in plan("--true-up", "year-end")["comparison"]:
        total = c["match"] + c["true_up_after_year_end"] + c["growth_by_year_end"]
        assert c["profit"] == pytest.approx(total, abs=0.02)


def test_tiny_match_loses_to_early_growth():
    result = plan("--return", "20", match="1c:5%")
    assert runs(result)[-1][0] == 0
    assert row(result, "recommended")["profit"] >= row(result, "even")["profit"]
    assert any("on purpose" in w for w in result["warnings"])


# Paydays

def dated(first, *extra, **changes):
    options = argv(*extra, **changes)
    at = options.index("--left")
    return k401.build_plan(k401.parse_args(options[:at] + options[at + 2:] + ["--next-payday", first]))


@pytest.mark.parametrize("first, frequency, count, last, following", [
    ("2027-01-15", "biweekly", 26, "2027-12-31", "2028-01-14"),
    ("2027-01-01", "biweekly", 27, "2027-12-31", "2028-01-14"),
    ("2026-12-18", "biweekly", 1, "2026-12-18", "2027-01-01"),
    ("2027-01-01", "weekly", 53, "2027-12-31", "2028-01-07"),
    ("2027-01-31", "monthly", 12, "2027-12-31", "2028-01-31"),
    ("2027-01-30", "monthly", 12, "2027-12-30", "2028-01-30"),
    ("2027-01-15", "semimonthly", 24, "2027-12-31", "2028-01-15"),
    ("2027-01-31", "semimonthly", 23, "2027-12-31", "2028-01-15"),
    ("2027-01-05", "semimonthly", 24, "2027-12-20", "2028-01-05"),
    ("2027-01-20", "semimonthly", 23, "2027-12-20", "2028-01-05")])
def test_paydays(first, frequency, count, last, following):
    days, after = k401.paydays(date.fromisoformat(first), frequency)
    assert (len(days), str(days[0]), str(days[-1]), str(after)) == (count, first, last, following)
    assert days == sorted(set(days))


def test_month_end_paydays_follow_short_months():
    days, _ = k401.paydays(date(2028, 1, 31), "monthly")
    assert [d.day for d in days[:4]] == [31, 29, 31, 30]


def test_dates_give_the_same_schedule_as_a_count():
    by_date, by_count = dated("2027-01-15"), plan()
    assert runs(by_date) == runs(by_count)
    assert by_date["elections"][1]["first_date"] == "2027-03-12"
    assert "Paycheck 5 (2027-03-12): 19%" in k401.render(by_date)
    assert by_count["paychecks"][0]["date"] is None


@pytest.mark.parametrize("day, expected", [
    ("2027-01-01", True), ("2027-01-02", True), ("2027-01-03", True), ("2027-01-04", False),
    ("2023-01-02", True), ("2026-01-02", False), ("2026-01-03", False), ("2027-07-01", False)])
def test_payday_that_may_move_into_december(day, expected):
    assert k401.may_be_paid_last_year(date.fromisoformat(day)) is expected


def test_year_boundary_warning():
    assert any("counts toward 2026" in w for w in dated("2026-12-18")["warnings"])
    assert any("counts toward 2026" in w for w in dated("2027-01-01")["warnings"])
    assert dated("2027-01-15")["warnings"] == []


# Falling years

def test_negative_return_keeps_schedule_and_shows_the_cost():
    result = plan("--return", "-10")
    assert runs(result) == runs(plan())
    assert row(result, "recommended")["growth_by_year_end"] < row(result, "even")["growth_by_year_end"] < 0
    assert any("falling year" in w for w in result["warnings"])


# Warnings

@pytest.mark.parametrize("extra, changes, text", [
    ([], {"left": 1}, "out of reach"),
    ([], {"ytd": 20000}, "part of the match is lost"),
    ([], {"ytd": 25000}, "April 15 of next year"),
    (["--true-up", "year-end"], {}, "still employed"),
    (["--true-up", "every-check"], {"ytd": 1000}, "not credited")])
def test_warning_appears(extra, changes, text):
    assert any(text in w for w in plan(*extra, **changes)["warnings"])


def test_ordinary_case_has_no_warnings():
    assert plan()["warnings"] == []


# Bad input

@pytest.mark.parametrize("extra, changes", [
    ([], {"income": -1}), ([], {"income": 0}), ([], {"income": "nan"}), ([], {"income": "abc"}),
    ([], {"ytd": -5}), ([], {"irs_max": 0}), ([], {"irs_max": "abc"}),
    ([], {"max_pct": 101}), ([], {"max_pct": 7.5}), ([], {"max_pct": 4}),
    ([], {"match": "50c:3%+100c:2%"}), ([], {"match": "0c:5%"}), ([], {"match": "100c:"}), ([], {"match": "100x5"}),
    ([], {"left": 0}), ([], {"left": 28}), ([], {"frequency": "daily"}),
    (["--bonus", "27:100"], {}), (["--raise", "0:100"], {}), (["--bonus", "100"], {}),
    (["--return", "-100"], {}), (["--return", "x"], {}), (["--next-payday", "2027-01-15"], {})])
def test_bad_input_is_one_line_and_nonzero(extra, changes, capsys):
    try:
        code = k401.main(argv(*extra, **changes))
    except SystemExit as stop:
        code = stop.code
    out, err = capsys.readouterr()
    assert code == 2 and out == ""
    assert err.startswith("error: ") and err.count("\n") == 1


@pytest.mark.parametrize("text", ["2027-02-30", "01/15/2027", "soon", "1999-01-01"])
def test_bad_payday_is_rejected(text):
    with pytest.raises(k401.InputError, match="--next-payday"):
        dated(text)


def test_irs_max_is_required(capsys):
    options = argv()
    at = options.index("--irs-max")
    with pytest.raises(SystemExit):
        k401.main(options[:at] + options[at + 2:])
    assert "--irs-max" in capsys.readouterr().err


# Output

def test_json_and_text_agree(capsys):
    assert k401.main(argv("--json")) == 0
    data = json.loads(capsys.readouterr().out)
    assert k401.main(argv()) == 0
    text = capsys.readouterr().out
    assert text.isascii()
    assert "Paychecks 1-4: 75%" in text and "Paycheck 5: 19%" in text
    for c in data["comparison"]:
        line = next(x for x in text.splitlines() if re.match(rf"\s*{c['schedule']}\s", x))
        for key in ("contributed", "match", "growth_by_year_end", "profit"):
            assert f"{c[key]:,.2f}" in line


@pytest.mark.parametrize("extra, changes", [
    ([], {}), (["--bonus", "5:20000", "--raise", "14:165000"], {}), ([], {"match": "none"}),
    ([], {"left": 1}), ([], {"left": 27}), ([], {"ytd": 24500}), ([], {"frequency": "weekly"})])
def test_never_exceeds_limit_or_plan_maximum(extra, changes):
    result = plan(*extra, **changes)
    assert result["paychecks"][-1]["total_for_year"] <= result["irs_max"]
    assert all(isinstance(p["percent"], int) and 0 <= p["percent"] <= 75 for p in result["paychecks"])
