from datetime import date

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st

from helpers import RETIREMENT, TAX, plan, row, runs, settings
from planner.match import min_percent
from planner.paydays import PERIODS
from planner.plan import build_plan, wages_so_far

BONUS_AND_RAISE = {"pay.bonuses": [{"paycheck": 5, "amount": 20000}], "pay.raises": [{"paycheck": 14, "salary": 165000}]}
MODEST = {**TAX, "pay.salary": 75000, "plan.irs_max": 25500, "plan.max_percent": 50, "plan.match": "100c:3%+50c:2%",
          "paycheck.take_home": 2235.51, "paycheck.contributed_percent": 5}


def warned(result, words):
    return any(words in warning for warning in result["warnings"])


# Reference schedules, worked out before the tool had settings files or taxes

def test_flat_pay():
    result = plan()
    assert runs(result) == [(75, 4), (19, 1), (5, 21)]
    assert (row(result)["contributed"], row(result)["match"]) == (24461.54, 7500.00)
    assert row(result, "maximum then zero")["match"] == 1730.77
    assert row(result, "even")["match"] == 7500.00
    assert result["warnings"] == []


def test_bonus_and_raise():
    result = plan(BONUS_AND_RAISE)
    assert runs(result) == [(75, 3), (65, 1), (5, 22)]
    assert (row(result)["contributed"], row(result)["match"]) == (24451.92, 8875.00)


def test_pay_cut():
    result = plan({"pay.raises": [{"paycheck": 3, "salary": 75000}]})
    assert [p["gross"] for p in result["paychecks"][1:3]] == [5769.23, 2884.62]
    assert row(result)["full_match_paychecks"] == 26


def test_no_match():
    assert runs(plan({"plan.match": "none"})) == [(75, 5), (49, 1), (0, 20)]


def test_true_ups():
    every, yearly = plan({"plan.true_up": "every-check"}), plan({"plan.true_up": "year-end"})
    assert runs(every)[-1][0] == 0 and row(every)["match"] == 7500.00
    assert runs(yearly)[-1][0] == 5 and row(yearly)["true_up_after_year_end"] == 0
    assert row(yearly, "maximum then zero")["true_up_after_year_end"] == 5769.23


def test_unknown_match_rate_reports_paychecks_not_dollars():
    result = plan({"plan.match": "5%"})
    assert runs(result) == runs(plan())
    assert row(result)["match"] is row(result)["profit"] is None
    assert row(result)["full_match_paychecks"] == 26
    assert row(result, "maximum then zero")["full_match_paychecks"] == 6


def test_dates_give_the_same_schedule_as_a_count():
    dated = plan({"pay.next_payday": date(2027, 1, 15), "pay.paychecks_left": None})
    assert runs(dated) == runs(plan())
    assert dated["elections"][1] == {
        "first": 5, "last": 5, "percent": 19, "traditional_percent": None, "roth_percent": None,
        "after_tax_percent": 0, "first_date": "2027-03-12", "last_date": "2027-03-12"}
    assert plan()["elections"][0]["first_date"] is None


@pytest.mark.parametrize("changes", [{}, {"pay.bonuses": [{"paycheck": 5, "amount": 20000}]}, {"plan.match": "none"},
                                     {"plan.true_up": "every-check"}, {"pay.contributed_so_far": 20000}])
def test_recommended_has_the_most_profit(changes):
    result = plan(changes)
    assert row(result)["profit"] == max(c["profit"] for c in result["comparison"])


def test_profit_is_match_plus_growth():
    for c in plan({"plan.true_up": "year-end"})["comparison"]:
        total = c["match"] + c["true_up_after_year_end"] + c["growth_by_year_end"]
        assert c["profit"] == pytest.approx(total, abs=0.02)


def test_falling_year_keeps_the_schedule_and_shows_the_cost():
    result = plan({"growth.yearly_return": -10})
    assert runs(result) == runs(plan())
    assert row(result)["growth_by_year_end"] < row(result, "even")["growth_by_year_end"] < 0


# The IRS limit on pay the match may count

def test_match_stops_at_the_pay_limit():
    high = {"pay.salary": 500000, "plan.match": "100c:4%", "plan.irs_max": 25500}
    result = plan(high)
    assert row(result)["match"] == 15000
    assert [p["match"] for p in result["paychecks"]][18:21] == [769.23, 384.62, 0]
    assert warned(result, "compensation limit")
    assert row(plan({**high, "plan.pay_limit": 500000}))["match"] == 20000


def test_a_bonus_can_cross_the_pay_limit():
    result = plan({"pay.salary": 260000, "pay.bonuses": [{"paycheck": 2, "amount": 200000}]})
    assert row(result)["match"] == pytest.approx(375000 * 0.05, abs=0.01)


def test_pay_before_this_plan_counts_toward_the_pay_limit():
    result = plan({"pay.salary": 520000, "pay.paychecks_left": 10, "plan.match": "100c:4%"})
    assert wages_so_far(settings({"pay.salary": 520000, "pay.paychecks_left": 10})) == 320000
    assert row(result)["match"] == 55000 * 0.04


# Take-home

def test_take_home_by_type():
    expected = {"roth": (937.43, 2235.51), "traditional": (1135.02, 2267.24)}
    for kind, (first, last) in expected.items():
        paid = plan({**MODEST, "contributions.type": kind})["paychecks"]
        assert (paid[0]["take_home"], paid[-1]["take_home"]) == pytest.approx((first, last), abs=0.02)  # stub is rounded


def test_take_home_is_unknown_without_a_stub():
    result = plan()
    assert result["kinds"] is None and result["paychecks"][0]["take_home"] is None
    taxed = plan(TAX)
    assert taxed["kinds"] and taxed["paychecks"][0]["take_home"] is None


def test_minimum_take_home_lowers_the_percent_and_stretches_the_schedule():
    # By hand, traditional: 47% leaves 2,884.62 - 1,355.77 - 220.67 payroll tax - 97.00 income tax = 1,211.18
    for kind, percent in (("roth", 40), ("traditional", 47)):
        result = plan({**MODEST, "contributions.type": kind, "paycheck.minimum": 1200})
        paid = [p["take_home"] for p in result["paychecks"]]
        assert runs(result)[0][0] == percent and min(paid) >= 1200
        one_more = plan({**MODEST, "contributions.type": kind, "plan.max_percent": percent + 1})
        assert one_more["paychecks"][0]["take_home"] < 1200
        assert row(result)["full_match_paychecks"] == 26


def test_minimum_that_costs_match():
    result = plan({**MODEST, "paycheck.minimum": 2300})
    assert warned(result, "cannot give 5%") and warned(result, "out of reach")
    assert row(result)["full_match_paychecks"] == 0
    assert not warned(result, "even with no contribution")


def test_minimum_that_cannot_be_met():
    result = plan({**MODEST, "paycheck.minimum": 5000})
    assert runs(result) == [(0, 26)]
    assert warned(result, "26 of 26 paychecks")


def test_a_bonus_paycheck_can_give_more_under_a_minimum():
    result = plan({**MODEST, "paycheck.minimum": 1500, "pay.bonuses": [{"paycheck": 3, "amount": 9000}]})
    percents = [p["percent"] for p in result["paychecks"]]
    assert percents[2] == 50 and percents[0] < 50


def test_contributions_never_exceed_what_taxes_leave():
    result = plan({**MODEST, "plan.max_percent": 100, "contributions.type": "roth"})
    assert runs(result)[0][0] < 100
    assert min(p["take_home"] for p in result["paychecks"]) >= 0


# Traditional, Roth and the best split

def test_types_are_labeled_only_when_chosen():
    assert plan(MODEST)["paychecks"][0]["roth_percent"] is None
    assert [c["choice"] for c in plan(MODEST)["kinds"]["choices"]] == ["all Roth", "all traditional"]
    roth = plan({**MODEST, "contributions.type": "roth"})["paychecks"][0]
    assert (roth["traditional_percent"], roth["roth_percent"]) == (0, 50)


def test_best_split_fills_the_top_bracket():
    result = plan({**MODEST, **RETIREMENT, "contributions.type": "best"})
    assert runs(result, "traditional_percent") == [(50, 4), (21, 1), (0, 21)]  # 6,375 is 221% of a paycheck
    assert runs(result) == runs(plan(MODEST))
    worth = {c["choice"]: c["value_at_retirement"] for c in result["kinds"]["choices"]}
    assert worth["this plan"] == max(worth.values())


def test_traditional_contributed_earlier_uses_up_the_top_bracket():
    result = plan({**MODEST, **RETIREMENT, "contributions.type": "best", "pay.contributed_so_far": 6375,
                   "contributions.traditional_so_far": 6375})
    assert runs(result, "traditional_percent") == [(0, 26)]


def test_break_even_table():
    parts = plan(MODEST)["kinds"]["slices"]
    assert [(p["dollars"], p["saves_percent"], p["break_even_percent"]) for p in parts] == [
        (6375, 22, 22), (19125, 12, 12)]
    assert plan(MODEST)["kinds"]["choices"][0]["value_at_retirement"] is None
    later = plan({**MODEST, **RETIREMENT})["kinds"]["slices"]
    assert all(p["break_even_percent"] < p["saves_percent"] for p in later)


# After-tax contributions

AFTER_TAX = {**MODEST, "contributions.type": "roth", "contributions.after_tax": 6000, "plan.total_limit": 75000}


def test_after_tax_fills_in_behind_everything_else():
    result = plan(AFTER_TAX)
    assert runs(result) == runs(plan(MODEST))
    assert runs(result, "after_tax_percent") == [(0, 16), (11, 1), (45, 4), (17, 1), (0, 4)]
    assert result["after_tax"] == {"contributed": 6000, "value_at_retirement": None}
    assert row(result) == row(plan(MODEST))  # no match on it, and no share of the IRS maximum


def test_total_limit_counts_everything():
    result = plan({**AFTER_TAX, "plan.total_limit": 32000, "plan.matched_so_far": 500})
    # 32,000 less 25,500 of yours, 3,000 of match and 500 matched before
    assert result["after_tax"]["contributed"] == 3000
    assert warned(result, "after-tax contributions fits")
    assert plan({**AFTER_TAX, "plan.total_limit": 20000})["after_tax"]["contributed"] == 0


def test_after_tax_respects_the_minimum_take_home():
    result = plan({**AFTER_TAX, "paycheck.minimum": 1000, "contributions.after_tax": 20000})
    assert min(p["take_home"] for p in result["paychecks"]) >= 1000
    assert result["after_tax"]["contributed"] > 0


def test_after_tax_without_taxes_or_type():
    plain = {"contributions.after_tax": 1000, "plan.total_limit": 75000}
    result = plan(plain)
    assert 900 < result["after_tax"]["contributed"] <= 1000


def test_after_tax_is_worth_more_converted():
    worth = [plan({**AFTER_TAX, **RETIREMENT, "contributions.after_tax_converted_to_roth": yes})["after_tax"]
             ["value_at_retirement"] for yes in (True, False)]
    assert worth[0] > worth[1]


# Warnings

@pytest.mark.parametrize("changes, words", [
    ({"pay.paychecks_left": 1}, "out of reach"),
    ({"pay.contributed_so_far": 20000}, "part of the match is lost"),
    ({"pay.contributed_so_far": 25000}, "April 15 of next year"),
    ({"plan.true_up": "year-end"}, "still employed"),
    ({"plan.true_up": "every-check", "pay.contributed_so_far": 1000}, "not credited"),
    ({"plan.true_up": "every-check", "pay.contributed_so_far": 20000}, "part of the match is lost"),
    ({"plan.match": "1c:5%", "growth.yearly_return": 20}, "on purpose"),
    ({"growth.yearly_return": -1}, "falling year"),
    ({"pay.next_payday": date(2026, 12, 18), "pay.paychecks_left": None}, "counts toward 2026"),
    ({"pay.next_payday": date(2027, 1, 1), "pay.paychecks_left": None}, "counts toward 2026")])
def test_warning(changes, words):
    assert warned(plan(changes), words)


@pytest.mark.parametrize("changes", [
    {}, {"plan.match": "none"}, {"pay.next_payday": date(2027, 1, 15), "pay.paychecks_left": None},
    {"pay.paychecks_left": 27}, MODEST, AFTER_TAX, {**MODEST, "paycheck.minimum": 900},
    {"plan.true_up": "every-check"}])
def test_ordinary_plans_have_no_warnings(changes):
    assert plan(changes)["warnings"] == []


# Anything at all

plans = st.fixed_dictionaries({
    "pay.salary": st.floats(15000, 900000), "pay.frequency": st.sampled_from(["weekly", "biweekly", "semimonthly", "monthly"]),
    "pay.paychecks_left": st.integers(1, 13), "pay.contributed_so_far": st.sampled_from([0, 0, 5000, 24000, 30000]),
    "pay.bonuses": st.lists(st.fixed_dictionaries({"paycheck": st.just(1), "amount": st.floats(1, 90000)}), max_size=2),
    "pay.raises": st.lists(st.fixed_dictionaries({"paycheck": st.just(1), "salary": st.floats(15000, 400000)}), max_size=1),
    "plan.irs_max": st.sampled_from([24500, 25500, 37250]), "plan.max_percent": st.integers(8, 100),
    "plan.match": st.sampled_from(["none", "5%", "50c:6%", "100c:3%+50c:2%", "200c:1%+25c:7%"]),
    "plan.true_up": st.sampled_from(["none", "year-end", "every-check"]), "plan.total_limit": st.sampled_from([30000, 75000]),
    "contributions.after_tax": st.sampled_from([0, 0, 3000, 60000]), "growth.yearly_return": st.floats(-40, 12)})
taxes = st.fixed_dictionaries({
    "tax.rate": st.floats(20, 45), "tax.next_rate": st.floats(0, 20), "tax.dollars_at_rate": st.floats(0, 40000),
    "paycheck.take_home": st.floats(0, 0.7), "paycheck.contributed_percent": st.floats(0, 30),
    "paycheck.contributed_type": st.sampled_from(["roth", "traditional"]),
    "paycheck.minimum": st.sampled_from([0, 0, 800, 3000]),
    "contributions.type": st.sampled_from(["roth", "traditional", "best"]),
    "retirement.tax_rate": st.floats(0, 40), "retirement.years_away": st.integers(0, 45)})


@hypothesis_settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(plans, st.one_of(st.just({}), taxes))
def test_rules_that_always_hold(base, tax):
    if tax:  # the stub is a share of one paycheck
        usual = base["pay.salary"] / PERIODS[base["pay.frequency"]]
        tax = {**tax, "paycheck.take_home": tax["paycheck.take_home"] * usual}
    s = settings({**base, **tax})
    result = build_plan(s)
    yours = row(result)["contributed"]
    extra = result["after_tax"]["contributed"] if result["after_tax"] else 0
    room = max(0, s.irs_max - s.contributed_so_far)

    assert yours <= room + 0.01
    assert extra <= s.after_tax + 0.01
    if extra:
        assert s.contributed_so_far + yours + extra + (row(result)["match"] or 0) <= s.total_limit + 0.01
    for p in result["paychecks"]:
        assert 0 <= p["percent"] <= p["percent"] + p["after_tax_percent"] <= s.max_percent
        if s.type:
            assert p["traditional_percent"] + p["roth_percent"] == p["percent"]
            assert min(p["traditional_percent"], p["roth_percent"]) >= 0
        if s.stub and p["percent"] + p["after_tax_percent"]:
            assert p["take_home"] >= s.stub.minimum - 0.01
    assert [n for e in result["elections"] for n in range(e["first"], e["last"] + 1)] == list(range(1, s.left + 1))
    if result["kinds"]:
        assert sum(part["dollars"] for part in result["kinds"]["slices"]) == pytest.approx(yours, abs=0.1)


@hypothesis_settings(max_examples=100, deadline=None)
@given(plans, st.sampled_from(["none", "50c:6%", "100c:3%+50c:2%", "200c:1%+25c:7%"]), st.floats(0, 12))
def test_recommended_is_never_beaten(base, match, yearly_return):
    s = settings({**base, "plan.match": match, "growth.yearly_return": yearly_return, "plan.true_up": "none",
                  "plan.pay_limit": 1e9, "contributions.after_tax": 0})
    result = build_plan(s)
    largest = max(p["gross"] for p in result["paychecks"])
    assert row(result)["profit"] >= max(c["profit"] for c in result["comparison"]) - 2 * largest * 0.02
    need = min_percent(s.tiers)
    if sum(p["gross"] for p in result["paychecks"]) * need / 100 <= s.irs_max - s.contributed_so_far - 0.5:
        assert min(p["percent"] for p in result["paychecks"]) >= need
