import itertools
from datetime import date

import pytest
from hypothesis import HealthCheck, example, given, settings as hypothesis_settings, strategies as st

from helpers import RETIREMENT, TAX, TODAY, plan, row, runs, settings
from planner.errors import InputError
from planner.match import compute_match, min_percent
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
    # 5% everywhere is 8,875 and 70% more of three paychecks is 12,115.38. That leaves 3,509.62: 60% of paycheck 4
    # wastes 48.08. 56% of it and 1% of the bonus paycheck, 257.69, would waste 21.15, but that earns 88 cents more
    # and is one more percent to set.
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


# Uneven pay with scarce room

def test_a_bonus_with_scarce_room_earns_the_match_it_can():
    # Paychecks of 3,000, 3,000 and 10,500 with 531.17 of room, as worked out in test_schedule.
    result = plan({"pay.salary": 36000, "pay.frequency": "monthly", "pay.paychecks_left": 3, "plan.irs_max": 531.17,
                   "pay.bonuses": [{"paycheck": 3, "amount": 7500}], "plan.match": "100c:4%"})
    assert [p["percent"] for p in result["paychecks"]] == [4, 3, 3]
    assert (row(result)["match"], result["unused_room"]) == (525, 6.17)
    assert row(result)["profit"] == max(c["profit"] for c in result["comparison"])


def test_a_bonus_too_large_for_the_room():
    result = plan({"pay.paychecks_left": 3, "pay.contributed_so_far": 24000,
                   "pay.bonuses": [{"paycheck": 2, "amount": 40000}]})
    paid = result["paychecks"]
    assert [p["percent"] for p in paid] == [5, 0, 3] and row(result)["match"] == 461.54
    # No whole percents earn more. 9% of a regular paycheck is already over the 500 of room.
    fits = [p for p in itertools.product(range(9), repeat=3)
            if sum(x["gross"] * q / 100 for x, q in zip(paid, p)) <= 500]
    most = max(sum(x["gross"] * min(q, 5) / 100 for x, q in zip(paid, p)) for p in fits)
    assert most == pytest.approx(461.54, abs=0.01)
    assert warned(result, "part of the match is lost")


# A yearly cap on the match. In the flat plan a paycheck of 5,769.23 earns 288.46, so 3,000 is ten paychecks and 2%
# of the eleventh.

CAP = {"plan.match_cap": 3000}
NO_MATCH = {"plan.match": "none"}


def test_match_cap_reached_mid_year():
    result = plan(CAP)
    # The match needs 3,000 of the room. Of the other 21,500, 70% more of five paychecks is 20,192.31 and 22% more of
    # the sixth is 1,269.23.
    assert runs(result) == [(75, 5), (27, 1), (5, 4), (2, 1), (0, 15)]
    assert (row(result)["contributed"], row(result)["match"]) == (24461.54, 3000)
    assert [p["match"] for p in result["paychecks"]][9:12] == [288.46, 115.38, 0]
    assert row(result)["full_match_paychecks"] == 26
    assert (row(result, "even")["match"], row(result, "maximum then zero")["match"]) == (3000, 1730.77)
    assert row(result)["profit"] == max(c["profit"] for c in result["comparison"])
    assert len(result["warnings"]) == 1 and warned(result, "yearly cap of $3,000.00")


def test_match_cap_counts_match_already_paid():
    # 1,000 is three paychecks and part of a fourth, which give 75% anyway.
    partly, reached = plan({**CAP, "plan.matched_so_far": 2000}), plan({**CAP, "plan.matched_so_far": 3000})
    assert runs(partly) == runs(reached) == runs(plan(NO_MATCH))
    assert (row(partly)["match"], row(reached)["match"]) == (1000, 0)
    assert row(reached)["profit"] == row(plan(NO_MATCH))["profit"]
    assert row(plan({**CAP, "plan.matched_so_far": 4000})) == row(reached)
    assert len(reached["warnings"]) == 1 and warned(reached, "yearly cap")


def test_match_cap_never_reached_changes_nothing():
    assert plan({"plan.match_cap": 7500.01}) == plan()
    assert plan({"plan.match_cap": 9000, **BONUS_AND_RAISE}) == plan(BONUS_AND_RAISE)
    assert plan({"plan.match_cap": 9000, "plan.true_up": "year-end"}) == plan({"plan.true_up": "year-end"})


def test_match_cap_with_each_true_up():
    every, yearly = plan({**CAP, "plan.true_up": "every-check"}), plan({**CAP, "plan.true_up": "year-end"})
    assert runs(every) == runs(plan(NO_MATCH)) and row(every)["match"] == 3000
    assert [p["match"] for p in every["paychecks"]][9:12] == [288.46, 115.38, 0]
    assert runs(yearly) == runs(plan(CAP)) and row(yearly)["true_up_after_year_end"] == 0
    # Stopping after six paychecks earns 1,730.77 in the year. The true-up then pays up to the cap, not up to 7,500.
    assert row(yearly, "maximum then zero")["true_up_after_year_end"] == 1269.23
    assert not warned(every, "lost") and not warned(yearly, "lost")


def test_match_cap_with_a_bonus():
    # The bonus paycheck earns 1,288.46. With the four before it and one after, that is 2,730.77, and paycheck 7
    # needs over 4% to earn the last 269.23. Those seven take 3,019.23 at 5%. Of the other 21,480.77, 70% more of
    # four paychecks is 16,153.85, 20% more of the bonus paycheck is 5,153.85 and 3% more of paycheck 6 is 173.08.
    result = plan({**CAP, "pay.bonuses": [{"paycheck": 5, "amount": 20000}]})
    assert runs(result) == [(75, 4), (25, 1), (8, 1), (5, 1), (0, 19)]
    assert [p["match"] for p in result["paychecks"]][4:8] == [1288.46, 288.46, 269.23, 0]
    assert (row(result)["contributed"], row(result)["match"]) == (24500, 3000)
    assert row(result)["profit"] == max(c["profit"] for c in result["comparison"])


def test_match_cap_in_a_falling_year():
    result = plan({**CAP, "growth.yearly_return": -10})
    assert runs(result) == runs(plan(CAP)) == runs(plan({**CAP, "growth.yearly_return": 0}))
    assert row(result)["match"] == 3000
    assert row(result)["growth_by_year_end"] < row(result, "even")["growth_by_year_end"] < 0
    assert warned(result, "falling year") and not warned(result, "lost")


def test_match_cap_reached_before_the_pay_limit():
    # 25,000 a paycheck: 5% of eight earns 8,000, 3% of the ninth earns 750 and 1% of the tenth earns 250.
    result = plan({"pay.salary": 650000, "plan.match": "100c:3%+50c:2%", "plan.match_cap": 9000})
    assert runs(result) == [(59, 1), (5, 7), (3, 1), (1, 1), (0, 16)] and row(result)["match"] == 9000
    assert row(result)["profit"] == 11032.68  # 5% of four, 3% of six and 2% of the next earned 11,026.05
    assert len(result["warnings"]) == 1 and warned(result, "yearly cap")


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


# 650,000 is 25,000 a paycheck, so the first 15 of 26 are under the limit. Each needs 1,250 for its full match.

def test_scarce_room_goes_to_pay_the_match_counts():
    high = {"pay.salary": 650000, "plan.match": "100c:3%+50c:2%"}
    result = plan(high)
    assert row(result)["match"] == 15000  # 4 cents on the dollar of 375,000; 15 x 1,250 fits in 24,500
    assert [p["percent"] for p in result["paychecks"]][1:] == [5] * 14 + [0] * 11
    assert warned(result, "does not keep the minimum going") and not warned(result, "on purpose")
    assert not warned(plan({**high, "plan.true_up": "every-check"}), "keeps the minimum going")


def test_the_minimum_keeps_going_past_the_pay_limit_when_there_is_room():
    result = plan({"pay.salary": 650000, "plan.match": "100c:3%+50c:2%", "plan.irs_max": 37250})  # 26 x 1,250 = 32,500
    assert row(result)["match"] == 15000 and min(p["percent"] for p in result["paychecks"]) == 5
    assert warned(result, "keeps the minimum going all year")


def test_scarce_room_late_in_the_year():
    # 17 paychecks of 20,000 are behind us, so the match counts 20,000, then 15,000, then nothing.
    # 2,000 of room: 5% of the first earns 600 + 200. The second needs 750, so 4%, and earns 450 + 150.
    result = plan({"pay.salary": 520000, "pay.paychecks_left": 9, "pay.contributed_so_far": 22500,
                   "plan.match": "100c:3%+50c:2%"})
    assert [p["percent"] for p in result["paychecks"]] == [6, 4] + [0] * 7
    assert row(result)["match"] == 1400
    assert not warned(result, "on purpose") and not warned(result, "match is lost")


def test_equal_match_rates_on_part_of_a_paycheck_stay_in_order():
    # Six paychecks of 54,482.28 came before, so the match counts 48,106.34 of the first one left: 1% of that at 200
    # cents and 7% at 25. Rounding once made two of those percents look unequal, and the later one was dropped.
    result = plan({"pay.salary": 653787.31, "pay.frequency": "monthly", "pay.paychecks_left": 6,
                   "plan.max_percent": 100, "plan.irs_max": 25500, "plan.match": "200c:1%+25c:7%"})
    assert runs(result) == [(46, 1), (0, 5)] and row(result)["match"] == 1803.99


def test_pay_before_this_plan_counts_toward_the_pay_limit():
    result = plan({"pay.salary": 520000, "pay.paychecks_left": 10, "plan.match": "100c:4%"})
    assert wages_so_far(settings({"pay.salary": 520000, "pay.paychecks_left": 10})) == 320000
    assert row(result)["match"] == 55000 * 0.04


def test_pay_from_the_stub_replaces_the_guess():
    # Hired in spring: 250,000 paid, not 320,000, so the match counts 125,000 more.
    result = plan({"pay.salary": 520000, "pay.paychecks_left": 10, "plan.match": "100c:4%", "pay.paid_so_far": 250000})
    assert row(result)["match"] == 125000 * 0.04
    assert row(plan({"pay.salary": 520000, "pay.paychecks_left": 10, "plan.match": "100c:4%", "pay.paid_so_far": 0}))[
        "match"] == 200000 * 0.04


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


def test_room_left_unused_to_stay_roth_is_not_called_out_of_reach():
    # 30% Roth leaves 2,379.74 - 865.38 = 1,514.36 and is 22,500 a year. Traditional can give 35% and reach 25,500,
    # but with a 30% tax rate in retirement that is worth less, so best stays Roth.
    guess = {**MODEST, "paycheck.minimum": 1500, "retirement.tax_rate": 30, "retirement.years_away": 30}
    best, traditional, roth = (plan({**guess, "contributions.type": kind}) for kind in ("best", "traditional", "roth"))
    assert (best["unused_room"], traditional["unused_room"], roth["unused_room"]) == (3000, 0, 3000)
    assert warned(best, "$3,000.00 of room goes unused on purpose") and not warned(best, "out of reach")
    assert warned(roth, "out of reach") and traditional["warnings"] == []


def test_out_of_reach_names_the_room_left_unused():
    result = plan({"pay.salary": 45000, "pay.frequency": "semimonthly", "pay.paychecks_left": 5,
                   "pay.contributed_so_far": 7742.33, "pay.bonuses": [{"paycheck": 5, "amount": 6478.51}],
                   "plan.irs_max": 32500, "plan.max_percent": 50, "plan.match": "50c:6%"})
    assert result["unused_room"] == 16830.92 and warned(result, "out of reach: $16,830.92 of room")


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


# With nothing contributed the MODEST paycheck leaves 2,884.62 - 284.21 - 220.67 = 2,379.74. A Roth percent costs
# 28.85 of that. A traditional one saves 22% tax, so it costs 22.50.

def test_best_goes_traditional_to_reach_the_match():
    low = {**MODEST, **RETIREMENT, "paycheck.minimum": 2265}  # 114.74 to spare: 3% Roth, or 5% traditional
    roth = plan({**low, "contributions.type": "roth"})
    assert runs(roth) == [(3, 26)] and row(roth)["match"] == 2250  # 3% of 75,000
    for rate in (15, 40):  # the match is not given up even when Roth is the better type
        best = plan({**low, "contributions.type": "best", "retirement.tax_rate": rate})
        assert runs(best) == runs(best, "traditional_percent") == [(5, 26)]
        assert row(best)["match"] == 3000  # 3%, and half of 2%
        assert best["paychecks"][0]["take_home"] == pytest.approx(2379.74 - 5 * 22.50, abs=0.02)
        assert not warned(best, "match is lost")


def test_best_lets_the_better_type_decide_when_the_cap_is_reached_either_way():
    # As above, 3% Roth earns 2,250 and 5% traditional 3,000. Under a cap of 2,250 neither earns more match.
    low = {**MODEST, **RETIREMENT, "paycheck.minimum": 2265, "contributions.type": "best", "plan.match_cap": 2250}
    roth, traditional = plan({**low, "retirement.tax_rate": 40}), plan({**low, "retirement.tax_rate": 15})
    assert runs(roth) == runs(roth, "roth_percent") == [(3, 26)]
    assert runs(traditional) == runs(traditional, "traditional_percent") == [(5, 26)]
    assert row(roth)["match"] == row(traditional)["match"] == 2250
    assert not warned(roth, "match is lost")


def test_traditional_wins_up_to_todays_rate_when_take_home_is_the_limit():
    # One tax rate. 379.74 to spare: 13% Roth, or 16% when at least 13% of it is traditional, which leaves
    # 2,379.74 - 461.54 + 22% of 375.00 = 2,000.70. Both are far below the IRS maximum. Traditional puts in more
    # for the same take-home, so it wins below 22%. When the dollars are the same either way it wins only below
    # 22% x 6.62 / 7.61 = 19.13%, the ordinary account against the plan over 30 years, so the last 3% stay Roth.
    held = {**MODEST, **RETIREMENT, "tax.dollars_at_rate": None, "tax.next_rate": None, "contributions.type": "best",
            "paycheck.minimum": 2000}
    below, above = plan({**held, "retirement.tax_rate": 20.5}), plan({**held, "retirement.tax_rate": 23.5})
    assert runs(below) == [(16, 26)] and runs(below, "traditional_percent") == [(13, 26)]
    assert runs(above) == runs(above, "roth_percent") == [(13, 26)]
    assert [p["break_even_percent"] for p in below["kinds"]["slices"] + above["kinds"]["slices"]] == [22, 22]
    assert [c["choice"] for c in below["kinds"]["choices"]] == ["all traditional", "this plan"]  # Roth cannot give 16%
    reached = plan({**held, "paycheck.minimum": 0})
    assert reached["kinds"]["slices"][0]["break_even_percent"] == 19.13 and len(reached["kinds"]["choices"]) == 3


def test_best_gives_more_only_when_traditional_is_the_better_type():
    # 1,200 allows 40% Roth or 47% traditional, as worked out above, and the IRS maximum is reached either way.
    for rate, most, kind in ((5, 47, "traditional_percent"), (40, 40, "roth_percent")):
        result = plan({**MODEST, **RETIREMENT, "contributions.type": "best", "paycheck.minimum": 1200,
                       "retirement.tax_rate": rate})
        assert runs(result)[0][0] == most and runs(result, kind) == runs(result)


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


# A limit on traditional dollars, for people whose catch-up contributions must be Roth. 4,000 a paycheck, so 1% is
# 40. Without the limit: 5% of 26 paychecks is 5,200, 45% more of 15 is 27,000 and 7% more of the next is 280.

LIMITED = {**TAX, "pay.salary": 104000, "plan.irs_max": 32500, "plan.max_percent": 50, "contributions.traditional_max": 24500}
SCARCE = {**LIMITED, "tax.dollars_at_rate": None, "tax.next_rate": None, "contributions.traditional_max": 8000,
          "contributions.type": "traditional", "paycheck.take_home": 2900, "paycheck.contributed_percent": 0,
          "paycheck.minimum": 2000}


@pytest.mark.parametrize("kind, later, traditional, chosen", [
    ("traditional", 15, [(50, 12), (12, 1), (0, 13)], (24480, 3575.10)),  # 12 x 2,000, then 480 of the 500 left
    ("best", 5, [(50, 12), (12, 1), (0, 13)], (24480, 3575.10)),  # traditional wins on every dollar it may have
    ("best", 15, [(50, 3), (9, 1), (0, 22)], (6360, 1399.20)),    # it wins only on the 6,375 taxed at 22%
    ("roth", 15, [(0, 26)], (0, 0))])
def test_traditional_max_with_each_type(kind, later, traditional, chosen):
    result = plan({**LIMITED, **RETIREMENT, "contributions.type": kind, "retirement.tax_rate": later})
    assert runs(result) == [(50, 15), (12, 1), (5, 10)]
    assert runs(result, "traditional_percent") == traditional
    # 6,375 at 22% is 1,402.50 and 18,105 at 12% is 2,172.60
    assert [(p["dollars"], p["saves_percent"]) for p in result["kinds"]["slices"]] == [(6375, 22), (18105, 12)]
    choices = {c["choice"]: (c["traditional"], c["tax_saved_this_year"]) for c in result["kinds"]["choices"]}
    assert choices == {"all Roth": (0, 0), "most traditional allowed": (24480, 3575.10), "this plan": chosen}
    worth = {c["choice"]: c["value_at_retirement"] for c in result["kinds"]["choices"]}
    assert kind != "best" or worth["this plan"] == max(worth.values())
    assert result["warnings"] == []


def test_traditional_max_already_used_up():
    # 8,000 of room: 5% of 26 paychecks is 5,200, 45% more of one is 1,800 and 25% more of the next is 1,000.
    for most in (24500, 20000):
        result = plan({**LIMITED, "contributions.type": "traditional", "contributions.traditional_max": most,
                       "pay.contributed_so_far": 24500, "contributions.traditional_so_far": 24500})
        assert runs(result) == [(50, 1), (30, 1), (5, 24)] and runs(result, "roth_percent") == runs(result)
        assert result["kinds"]["slices"] == []
        assert [(c["traditional"], c["tax_saved_this_year"]) for c in result["kinds"]["choices"]] == [(0, 0)] * 3


def test_traditional_max_counts_traditional_so_far():
    # 4,500 of the 24,500 is left: 2 x 2,000, then 480 of the 500. The top bracket is already used up.
    result = plan({**LIMITED, "contributions.type": "traditional", "plan.irs_max": 52500, "pay.contributed_so_far": 20000,
                   "contributions.traditional_so_far": 20000})
    assert runs(result, "traditional_percent") == [(50, 2), (12, 1), (0, 23)]
    assert result["kinds"]["choices"][-1]["tax_saved_this_year"] == 537.60  # 12% of 4,480


@pytest.mark.parametrize("tax, most, eighth, left", [
    # One rate. 900 to spare and a traditional percent costs 31.20, so 28%, or 22% Roth. 8,000 is seven paychecks of
    # 1,120 and 160 more: 4% traditional costs 124.80 and the 775.20 left is 19% Roth. 20% Roth would leave 1,975.20.
    ({}, 28, (23, 4), 2900 - 920 + 0.22 * 160),
    # Two rates. Payroll taxes the first 6,375 / 26 = 245.19 of a paycheck's traditional dollars at 22% and the rest
    # at 12%, so t% costs 35.20t - 24.52: 26%. 8,000 is seven paychecks of 1,040 and 720 more: 18% traditional costs
    # 720 - 53.94 - 56.98 = 609.08 and the 290.92 left is 7% Roth.
    ({"tax.dollars_at_rate": 6375, "tax.next_rate": 12}, 26, (25, 18), 2900 - 1000 + 53.94 + 56.98)])
def test_traditional_max_under_a_take_home_minimum(tax, most, eighth, left):
    result = plan({**SCARCE, **tax})
    assert runs(result) == [(most, 7), (eighth[0], 1), (22, 18)]
    assert runs(result, "traditional_percent") == [(most, 7), (eighth[1], 1), (0, 18)]
    paid = [p["take_home"] for p in result["paychecks"]]
    assert paid[7] == pytest.approx(left, abs=0.01) and min(paid) >= 2000 and paid[8] == 2900 - 880
    assert row(result)["full_match_paychecks"] == 26 and warned(result, "out of reach") and len(result["warnings"]) == 1
    # best makes only as much traditional as the minimum needs, so the 8,000 lasts longer: 25% of eight paychecks.
    # With 3% Roth that leaves 2,900 - 1,120 + 220 = 2,000.00, and with 1% it leaves 2,900 - 1,040 + 53.94 + 90.58.
    best = plan({**SCARCE, **tax, **RETIREMENT, "contributions.type": "best", "retirement.tax_rate": 5})
    assert (runs(best), runs(best, "traditional_percent")) == ([(most, 8), (22, 18)], [(25, 8), (0, 18)])
    assert min(p["take_home"] for p in best["paychecks"]) == pytest.approx(2000 if most == 28 else 2004.52, abs=0.01)


@pytest.mark.parametrize("kind", ["traditional", "best"])
def test_traditional_max_keeps_what_later_paychecks_need_for_the_match(kind):
    # 192 to spare. 4% Roth costs 160. 5% costs 200 less 8.80 for each traditional percent, so the match needs one,
    # and 6% has to be all traditional: 187.20. The 800 allowed is 20 percents: one for each paycheck, 5 more for
    # each of the first two and 2 more for the third, which gives 5% with them and could give 6% only with 6.
    result = plan({**SCARCE, **RETIREMENT, "contributions.type": kind, "paycheck.minimum": 2708,
                   "pay.contributed_so_far": 23700, "contributions.traditional_so_far": 23700,
                   "contributions.traditional_max": 24500}, paychecks_left=8)
    assert runs(result) == [(6, 2), (5, 6)]
    assert runs(result, "traditional_percent") == [(6, 2), (3, 1), (1, 5)]
    assert row(result)["full_match_paychecks"] == 8 and min(p["take_home"] for p in result["paychecks"]) >= 2708


def test_traditional_max_never_reached_changes_nothing():
    for kind in ("traditional", "best"):
        free = {**SCARCE, **RETIREMENT, "contributions.type": kind, "contributions.traditional_max": None}
        assert plan({**free, "contributions.traditional_max": 32500}) == plan(free)


# Every mix of traditional and Roth on every paycheck, with its own arithmetic, as below.

@hypothesis_settings(max_examples=80, deadline=None)
@given(st.integers(1, 3), st.sampled_from(["none", "100c:2%", "100c:3%+50c:2%"]), st.floats(0, 220),
       st.sampled_from([120, 520, 30000]), st.sampled_from([(24, 1e9, 0), (30, 1000, 12), (22, 3000, 12)]),
       st.sampled_from([5, 15, 45]), st.sampled_from([0, 40, 130, 200, 500]), st.sampled_from([0, 100]),
       st.sampled_from(["roth", "traditional", "best"]))
def test_traditional_max_against_every_mix(count, match, spare, room, tax, later, most, before, kind):
    rate, top, below = tax
    result = plan({"pay.salary": 104000, "pay.paychecks_left": count, "plan.irs_max": room + before, "plan.max_percent": 6,
                   "plan.match": match, "contributions.type": kind, "tax.rate": rate, "tax.dollars_at_rate": top,
                   "tax.next_rate": below, "paycheck.take_home": 2900, "paycheck.contributed_percent": 0,
                   "paycheck.minimum": 2900 - spare, "retirement.tax_rate": later, "retirement.years_away": 30,
                   "pay.contributed_so_far": before, "contributions.traditional_so_far": before,
                   "contributions.traditional_max": most})
    allowed = max(0, most - before)
    tiers = [(int(width), float(cents) / 100) for cents, width in (part.rstrip("%").split("c:") for part in match.split("+")
                                                                   if part != "none")]

    def withheld_less(traditional):  # payroll treats every paycheck as if it were this one
        return (min(traditional * 26, top) * rate + max(0, traditional * 26 - top) * below) / 100 / 26

    def match_on(mix):
        total = 0
        for traditional, roth in mix:
            left = 40 * (traditional + roth)
            for width, cents in tiers:
                total += min(left, 40 * width) * cents
                left -= min(left, 40 * width)
        return total

    one = [(t, r) for t in range(7) for r in range(7 - t) if 2900 - 40 * (t + r) + withheld_less(40 * t) >= 2900 - spare - 1e-6]
    every = [mix for mix in itertools.product(one, repeat=count)
             if sum(40 * (t + r) for t, r in mix) <= room + 1e-6 and sum(40 * t for t, _ in mix) <= allowed + 1e-6]
    got = tuple((p["traditional_percent"], p["roth_percent"]) for p in result["paychecks"])
    assert got in every
    traditional, roth = (sum(40 * part[i] for part in got) for i in (0, 1))
    assert result["kinds"]["choices"][-1]["traditional"] == traditional
    saved = (min(traditional, max(0, top - before)) * rate + max(0, traditional - max(0, top - before)) * below) / 100
    assert result["kinds"]["choices"][-1]["tax_saved_this_year"] == pytest.approx(saved, abs=0.01)
    all_roth = [mix for mix in every if not any(t for t, _ in mix)]
    if kind == "roth":
        assert traditional == 0
    else:  # the limit never costs match that Roth alone would earn
        assert match_on(got) >= max(match_on(mix) for mix in all_roth) - 1e-6
    if kind == "traditional":  # Roth only once less than 1% of a paycheck is left under the limit, and never less than Roth
        assert roth == 0 or allowed - traditional < 40 - 1e-6
        assert sum(sum(part) for part in got) >= max(sum(r for _, r in mix) for mix in all_roth)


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


def test_match_cap_leaves_more_room_under_the_total_limit():
    # As above, but the cap stops the match at 2,000: 32,000 less 25,500 of yours, 1,500 of match and 500 before
    result = plan({**AFTER_TAX, "plan.total_limit": 32000, "plan.matched_so_far": 500, "plan.match_cap": 2000})
    assert (row(result)["match"], result["after_tax"]["contributed"]) == (1500, 4500)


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
    ({"pay.next_payday": date(2027, 1, 1), "pay.paychecks_left": None}, "counts toward 2026"),
    ({"growth.yearly_return": 0.07}, "growth.yearly_return is 0.07%. If you meant 7%, write 7"),
    ({**RETIREMENT, "retirement.yearly_return": -0.05}, "retirement.yearly_return is -0.05%. If you meant -5%, write -5")])
def test_warning(changes, words):
    assert warned(plan(changes), words)


def test_a_first_payday_in_a_past_year_is_flagged_once():
    s = settings({"pay.next_payday": date(2027, 1, 15), "pay.paychecks_left": None})
    for today, count in ((date(2026, 6, 1), 0), (date(2027, 12, 31), 0), (date(2028, 1, 1), 1)):
        assert sum("is in a past year" in w for w in build_plan(s, today)["warnings"]) == count
    assert not warned(build_plan(settings(), date(2028, 1, 1)), "past year")  # no dates, nothing to check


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
    "pay.paid_so_far": st.sampled_from([None, None, 0, 200000]),
    "contributions.traditional_max": st.sampled_from([None, None, 0, 3000, 24500]),
    "contributions.after_tax": st.sampled_from([0, 0, 3000, 60000]), "growth.yearly_return": st.floats(-40, 12)})
taxes = st.fixed_dictionaries({
    "tax.rate": st.floats(20, 45), "tax.next_rate": st.floats(1, 20), "tax.dollars_at_rate": st.floats(0, 40000),
    "paycheck.take_home": st.floats(0, 0.7), "paycheck.contributed_percent": st.sampled_from([0, 1.5, 5, 30]),
    "paycheck.contributed_type": st.sampled_from(["roth", "traditional"]),
    "paycheck.minimum": st.sampled_from([0, 0, 800, 3000]),
    "contributions.type": st.sampled_from(["roth", "traditional", "best"]),
    "retirement.tax_rate": st.one_of(st.just(0), st.floats(1, 40)), "retirement.years_away": st.integers(0, 45)})


@hypothesis_settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(plans, st.one_of(st.just({}), taxes))
def test_rules_that_always_hold(base, tax):
    if tax:  # the stub is a share of one paycheck
        usual = base["pay.salary"] / PERIODS[base["pay.frequency"]]
        tax = {**tax, "paycheck.take_home": tax["paycheck.take_home"] * usual}
    if base["plan.match"] == "5%":  # after-tax needs the match in dollars
        base = {**base, "contributions.after_tax": 0}
    s = settings({**base, **tax})
    result = build_plan(s)
    yours = row(result)["contributed"]
    extra = result["after_tax"]["contributed"] if result["after_tax"] else 0
    room = max(0, s.irs_max - s.contributed_so_far)

    assert yours <= room + 0.01
    assert extra <= s.after_tax + 0.01
    if extra:
        assert s.contributed_so_far + yours + extra + row(result)["match"] <= s.total_limit + 0.01
    for p in result["paychecks"]:
        assert 0 <= p["percent"] <= p["percent"] + p["after_tax_percent"] <= s.max_percent
        if s.type:
            assert p["traditional_percent"] + p["roth_percent"] == p["percent"]
            assert min(p["traditional_percent"], p["roth_percent"]) >= 0
        if s.stub and p["percent"] + p["after_tax_percent"]:
            assert p["take_home"] >= s.stub.minimum - 0.01
    assert [n for e in result["elections"] for n in range(e["first"], e["last"] + 1)] == list(range(1, s.left + 1))
    pre = sum(p["gross"] * (p["traditional_percent"] or 0) / 100 for p in result["paychecks"])
    assert pre <= max(0, (s.traditional_max if s.traditional_max is not None else 1e9) - s.traditional_so_far) + 0.01
    if result["kinds"]:
        assert pre - 0.1 <= sum(part["dollars"] for part in result["kinds"]["slices"]) <= yours + 0.1
        if s.traditional_max is None:
            assert sum(part["dollars"] for part in result["kinds"]["slices"]) == pytest.approx(yours, abs=0.1)


UNEVEN = {"pay.salary": 36000, "pay.frequency": "monthly", "pay.paychecks_left": 3, "pay.contributed_so_far": 0,
          "pay.bonuses": [{"paycheck": 3, "amount": 7500}], "pay.raises": [], "plan.irs_max": 531.17,
          "plan.max_percent": 50}


@hypothesis_settings(max_examples=100, deadline=None)
@given(plans, st.sampled_from(["none", "50c:6%", "100c:3%+50c:2%", "200c:1%+25c:7%"]), st.floats(0, 12),
       st.sampled_from(["none", "every-check"]), st.sampled_from([None, None, 0, 700, 4000]), st.integers(1, 13))
@example(UNEVEN, "100c:4%", 7, "none", None, 3)  # the even schedule earned 525 of match and the recommended one 450
def test_recommended_is_never_beaten(base, match, yearly_return, true_up, match_cap, bonus_paycheck):
    bonuses = [{**bonus, "paycheck": min(bonus_paycheck, base["pay.paychecks_left"])} for bonus in base["pay.bonuses"]]
    s = settings({**base, "pay.bonuses": bonuses, "plan.match": match, "growth.yearly_return": yearly_return,
                  "plan.true_up": true_up, "plan.match_cap": match_cap, "plan.pay_limit": 1e9,
                  "plan.total_limit": None, "contributions.after_tax": 0})
    result = build_plan(s)
    assert row(result)["profit"] == max(c["profit"] for c in result["comparison"])
    need = min_percent(s.tiers)
    if (sum(p["gross"] for p in result["paychecks"]) * need / 100 <= s.irs_max - s.contributed_so_far - 0.5
            and match_cap is None and true_up == "none"):
        assert min(p["percent"] for p in result["paychecks"]) >= need


# Every schedule and every mix of traditional and Roth, with its own arithmetic. Pay is 4,000 a paycheck, 2,900 of it
# take-home with nothing contributed, so 1% is 40.

@hypothesis_settings(max_examples=60, deadline=None)
@given(st.integers(1, 3), st.integers(5, 6), st.sampled_from(["none", "100c:2%", "100c:3%+50c:2%", "50c:4%"]),
       st.floats(0, 220), st.sampled_from([120, 520, 30000]), st.sampled_from([(24, 1e9, 0), (30, 1000, 12), (22, 3000, 12)]),
       st.sampled_from([0, 10, 18, 21, 23, 29, 45]), st.sampled_from([0, 20, 30]))
def test_best_against_every_schedule_and_mix_under_a_minimum(count, cap, match, spare, room, tax, later, years):
    rate, top, below = tax
    result = plan({"pay.salary": 104000, "pay.paychecks_left": count, "plan.irs_max": room, "plan.max_percent": cap,
                   "plan.match": match, "contributions.type": "best", "tax.rate": rate, "tax.dollars_at_rate": top,
                   "tax.next_rate": below, "paycheck.take_home": 2900, "paycheck.contributed_percent": 0,
                   "paycheck.minimum": 2900 - spare, "retirement.tax_rate": later, "retirement.years_away": years})
    tiers = [(int(width), float(cents) / 100) for cents, width in (part.rstrip("%").split("c:") for part in match.split("+")
                                                                   if part != "none")]
    inside = 1.07 ** years
    outside = 1 + (inside - 1) * 0.85

    def tax_saved(traditional):
        return (min(traditional, top) * rate + max(0, traditional - top) * below) / 100

    def match_on(mix):
        total = 0
        for traditional, roth in mix:
            left = 40 * (traditional + roth)
            for width, cents in tiers:
                total += min(left, 40 * width) * cents
                left -= min(left, 40 * width)
        return total

    def worth(mix):
        """In retirement, after tax, with any take-home above the minimum invested outside the plan."""
        put_in, traditional = sum(40 * (t + r) for t, r in mix), sum(40 * t for t, _ in mix)
        taxed_later = traditional + match_on(mix)
        return ((put_in + match_on(mix) - taxed_later * later / 100) * inside
                + (tax_saved(traditional) - put_in) * outside)

    one = [(t, r) for t in range(cap + 1) for r in range(cap + 1 - t)
           if 2900 - 40 * (t + r) + tax_saved(40 * t * 26) / 26 >= 2900 - spare - 1e-6]
    every = [mix for mix in itertools.product(one, repeat=count) if sum(40 * (t + r) for t, r in mix) <= room + 1e-6]
    got = tuple((p["traditional_percent"], p["roth_percent"]) for p in result["paychecks"])
    assert got in every
    most_match = max(match_on(mix) for mix in every)
    assert match_on(got) >= most_match - 1e-6
    # Among the plans with that match, none is worth more by over half a percent of pay a paycheck.
    assert worth(got) >= max(worth(mix) for mix in every if match_on(mix) >= most_match - 1e-6) - 20 * inside * count


@hypothesis_settings(max_examples=150, deadline=None)
@given(st.integers(2, 4), st.sampled_from(["100c:1%+50c:2%", "100c:3%+50c:2%", "25c:5%", "3%"]),
       st.sampled_from(["none", "year-end", "every-check"]), st.sampled_from([0, 10000, 25000]), st.integers(100, 3000),
       st.integers(-500, 700), st.sampled_from([0, 15, 40]))
@example(2, "100c:1%+50c:2%", "none", 10000, 200, 78, 0)
def test_best_never_earns_less_match_than_roth(count, match, true_up, bonus, room, spare, later):
    # Uneven pay and scarce room: a higher traditional limit must not let one paycheck crowd out another's match.
    low = {"pay.salary": 120000, "pay.frequency": "monthly", "pay.paychecks_left": count, "plan.irs_max": room,
           "pay.bonuses": [{"paycheck": 2, "amount": bonus}] if bonus else [], "plan.match": match,
           "plan.true_up": true_up, **TAX, **RETIREMENT, "retirement.tax_rate": later, "paycheck.take_home": 7000,
           "paycheck.contributed_percent": 0, "paycheck.minimum": 7000 - spare}

    def earned(kind):
        s = settings({**low, "contributions.type": kind})
        got = build_plan(s)["paychecks"]
        paid, catch_up = compute_match([p["gross"] for p in got], [p["gross"] * p["percent"] / 100 for p in got], s.tiers, s.true_up)
        return sum(paid) + catch_up

    assert earned("best") >= earned("roth") - 0.05


def test_break_even_when_no_type_can_give_more():
    # Regular paychecks are already below the minimum, so they give nothing. The bonus paycheck gives the plan's
    # own 5% either way, so both types put in the same dollars and the tax saved is invested outside.
    result = plan({**MODEST, **RETIREMENT, "contributions.type": "best", "plan.max_percent": 5, "pay.paychecks_left": 3,
                   "pay.bonuses": [{"paycheck": 3, "amount": 20000}], "paycheck.minimum": 5000})
    assert [p["percent"] for p in result["paychecks"]] == [0, 0, 5]
    assert result["kinds"]["slices"][0]["break_even_percent"] == 19.13


def test_a_january_payday_paid_in_december_counts_this_year():
    # 2027-01-01 is a holiday, so that check can be paid on Thursday, December 31.
    dated = {"pay.paychecks_left": None, "pay.next_payday": date(2026, 12, 18), "pay.contributed_so_far": 16000}
    missed, counted = plan(dated), plan({**dated, "pay.paid_before_new_year": True})
    assert [p["date"] for p in missed["paychecks"]] == ["2026-12-18"]
    assert warned(missed, "set pay.paid_before_new_year = true")
    assert [p["date"] for p in counted["paychecks"]] == ["2026-12-18", "2026-12-31"]
    assert not warned(counted, "paid in December")
    by_count = plan({"pay.contributed_so_far": 16000}, paychecks_left=2)
    assert [p["percent"] for p in counted["paychecks"]] == [p["percent"] for p in by_count["paychecks"]]
    # A year whose next payday is a working day is left alone.
    usual = {**dated, "pay.next_payday": date(2027, 1, 15)}
    assert plan(usual) == plan({**usual, "pay.paid_before_new_year": True})


def test_a_first_payday_paid_in_december_is_refused():
    first = {"pay.paychecks_left": None, "pay.next_payday": date(2027, 1, 1)}
    assert warned(plan(first), "use the payday after it")
    with pytest.raises(InputError, match="counts toward last year"):
        plan({**first, "pay.paid_before_new_year": True})
