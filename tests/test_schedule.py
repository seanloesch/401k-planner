import itertools
from math import inf

import pytest
from hypothesis import example, given, settings, strategies as st

from planner.match import compute_match, min_percent
from planner.schedule import allocate, bonus_pay, earliest, growth_factors, regular_pay, schedules

TWO_TIERS = [(3, 1.0), (2, 0.5)]


def recommend(pays, room, cap, tiers=TWO_TIERS, true_up="none", annual_return=0.07, match_cap=inf):
    caps = cap if isinstance(cap, list) else [cap] * len(pays)
    factors = growth_factors(len(pays), 26, annual_return)
    return schedules(pays, pays, room, caps, tiers, true_up, factors, match_cap)["recommended"]


# Pay

def test_regular_pay():
    assert regular_pay(26000, 26, 3) == [1000, 1000, 1000]
    assert regular_pay(26000, 26, 4, [(3, 52000)]) == [1000, 1000, 2000, 2000]
    assert regular_pay(26000, 26, 4, [(4, 13000), (2, 52000)]) == [1000, 2000, 2000, 500]
    assert regular_pay(26000, 26, 2, [(1, 52000)]) == [2000, 2000]


def test_bonus_pay():
    assert bonus_pay(3) == [0, 0, 0]
    assert bonus_pay(3, [(1, 500), (3, 200), (1, 50)]) == [550, 0, 200]


# Handing out room

@pytest.mark.parametrize("room, expected", [
    (0, [0, 0, 0]), (9.99, [0, 0, 0]), (10, [1, 0, 0]), (500, [50, 0, 0]), (505, [50, 0, 0]), (510, [50, 1, 0]),
    (1500, [50, 50, 50]), (1e9, [50, 50, 50])])
def test_earliest_first(room, expected):
    assert allocate([1000.0] * 3, room, [50] * 3, earliest) == expected


def test_caps_apply_to_each_paycheck():
    assert allocate([1000.0] * 4, 1e9, [0, 10, 50, 3], earliest) == [0, 10, 50, 3]


def test_room_left_by_a_large_paycheck_goes_to_a_smaller_one():
    assert allocate([10000.0, 1000.0], 250, [50, 50], earliest) == [2, 5]


# The recommendation

def test_shape_maximum_then_one_step_then_minimum():
    assert recommend([1000.0] * 6, 1500, 50) == [50, 50, 35, 5, 5, 5]


def test_scarce_room_fills_the_richer_tier_everywhere_first():
    assert recommend([1000.0] * 4, 120, 50) == [3, 3, 3, 3]
    assert recommend([1000.0] * 4, 140, 50) == [5, 3, 3, 3]
    assert recommend([1000.0] * 4, 80, 50) == [3, 3, 2, 0]


def test_no_match_or_every_check_true_up_goes_to_zero():
    assert recommend([1000.0] * 4, 800, 50, tiers=[]) == [50, 30, 0, 0]
    assert recommend([1000.0] * 4, 800, 50, true_up="every-check") == [50, 30, 0, 0]
    assert recommend([1000.0] * 4, 800, 50, true_up="year-end") == [50, 20, 5, 5]


def test_minimum_equal_to_maximum():
    assert recommend([1000.0] * 4, 1e9, 5) == [5, 5, 5, 5]


def test_a_low_cap_on_one_paycheck_moves_its_dollars_later():
    assert recommend([1000.0] * 4, 800, [50, 2, 50, 50]) == [50, 2, 23, 5]


def test_tiny_match_loses_to_a_high_return():
    assert recommend([1000.0] * 26, 2000, 50, tiers=[(5, 0.01)], annual_return=0.5)[-1] == 0


# Uneven pay

def test_a_large_percent_that_did_not_fit_is_tried_first():
    # 1% is 30, 30 and 105, matched up to 4%. Taken in order of value that is 4%, 4% and 2%, which is 450 matched,
    # and the 81.17 left only fits unmatched percents. 4%, 3% and 3% is 525, all matched. No mix of 30s and 105s
    # comes closer to 531.17: three 105s and seven 30s is 525, four and three is 510, two and eight is 450.
    assert recommend([3000.0, 3000.0, 10500.0], 531.17, 50, tiers=[(4, 1.0)]) == [4, 3, 3]


def test_a_percent_too_large_for_the_room_is_left_out():
    # 1% of the bonus paycheck is 457.69, which leaves no room for another. Eight 1% slices of the others are 461.54.
    assert recommend([5769.23, 45769.23, 5769.23], 500, 75, tiers=[(5, 1.0)]) == [5, 0, 3]


def test_the_search_finds_what_neither_alternative_does():
    # 1% is 10, 10 and 90, matched up to 4%. Taken in order of value, 310 buys 4%, 4% and 2%, which is 260 matched,
    # and 50 more unmatched. 4% of the first and 3% of the last is 310, all matched. Even is 7%, 6% and 2%.
    options = schedules([1000.0, 1000.0, 9000.0], [1000.0, 1000.0, 9000.0], 310, [10] * 3, [(4, 1.0)], "none",
                        growth_factors(3, 26, 0.07))
    assert options["recommended"] == [4, 0, 3] and options["even"] == [7, 6, 2]


def test_an_alternative_that_earns_more_is_recommended():
    # 1% is 20, 30, 20 and 90, matched up to 4%. 3% of each is 480, all matched, and the search does not get there.
    pays = [2000.0, 3000.0, 2000.0, 9000.0]
    options = schedules(pays, pays, 480, [50] * 4, [(4, 1.0)], "none", growth_factors(4, 26, 0.07))
    assert options["recommended"] == options["even"] == [3, 3, 3, 3]


def test_a_few_cents_are_not_worth_one_more_change():
    # No match. 1% is 10, 20, 90 and 90, so 555 buys 10%, 10% and 2% with 75 left over. 9% of the second and 3% of
    # the third would leave 5 over, for 13 cents more growth and one more percent to set.
    assert recommend([1000.0, 2000.0, 9000.0, 9000.0], 555, 10, tiers=[]) == [10, 10, 2, 0]
    # The same goes with a match: 4%, 3%, 3% and 0% earns 5 cents more than 4%, 4%, 2% and 2%.
    assert recommend([2000.0, 1000.0, 3000.0, 1000.0], 205, 10, tiers=[(4, 1.0)]) == [4, 4, 2, 2]


# A yearly cap on the match. With TWO_TIERS a paycheck of 1,000 earns 30 on its first 3% and 40 on 5%.

def test_nothing_is_held_back_after_the_match_cap():
    assert recommend([1000.0] * 6, 700, 50) == [45, 5, 5, 5, 5, 5]
    # 100 of match is 5%, 5% and 2%. The other 580 of room goes in as early as it can.
    assert recommend([1000.0] * 6, 700, 50, match_cap=100) == [50, 18, 2, 0, 0, 0]
    assert recommend([1000.0] * 6, 700, 50, match_cap=100, true_up="year-end") == [50, 18, 2, 0, 0, 0]


def test_match_cap_already_reached_is_like_no_match():
    assert recommend([1000.0] * 6, 700, 50, match_cap=0) == [50, 20, 0, 0, 0, 0]
    assert recommend([1000.0] * 6, 700, 50, tiers=[]) == [50, 20, 0, 0, 0, 0]


@pytest.mark.parametrize("match_cap", [240.01, 5000, inf])
def test_match_cap_never_reached_changes_nothing(match_cap):
    assert recommend([1000.0] * 6, 700, 50, match_cap=match_cap) == [45, 5, 5, 5, 5, 5]
    uneven = [1000.0, 1000.0, 4000.0]
    assert recommend(uneven, 205, 50, match_cap=match_cap) == recommend(uneven, 205, 50)


def test_match_cap_with_scarce_room():
    # 80 of room buys at most 50 of match: 7% earns 40, and 1% of the next paycheck earns 10. Without the cap the
    # same room buys 80 on first percents.
    assert recommend([1000.0] * 4, 80, 50, match_cap=50) == [7, 1, 0, 0]
    assert recommend([1000.0] * 4, 80, 50, match_cap=50, true_up="every-check") == [8, 0, 0, 0]


def test_match_cap_with_a_bonus():
    # The bonus paycheck earns 160 at 5%, so 200 is reached there and nothing is held back for the last two.
    assert recommend([1000.0, 4000.0, 1000.0, 1000.0], 600, 50) == [30, 5, 5, 5]
    assert recommend([1000.0, 4000.0, 1000.0, 1000.0], 600, 50, match_cap=200) == [40, 5, 0, 0]


def test_even_is_level():
    pays = [1000.0] * 5
    even = schedules(pays, pays, 1020, [50] * 5, TWO_TIERS, "none", growth_factors(5, 26, 0.07))["even"]
    assert even == [21, 21, 20, 20, 20]


def profit(pays, percents, tiers, factors):
    put_in = [pay * p / 100 for pay, p in zip(pays, percents)]
    paid = compute_match(pays, put_in, tiers, "none")[0]
    return sum(paid) + sum((c + m) * (f - 1) for c, m, f in zip(put_in, paid, factors))


small = st.integers(1, 4).flatmap(lambda n: st.tuples(
    st.one_of(st.just([5000.0] * n), st.lists(st.sampled_from([4000.0, 5769.23, 12000.0, 20000.0]), min_size=n, max_size=n)),
    st.lists(st.integers(0, 6), min_size=n, max_size=n)))


@given(small, st.floats(0, 1.1), st.sampled_from([[], [(3, 1.0)], [(5, 0.5)], TWO_TIERS]), st.sampled_from([0, 0.07, 0.2]))
def test_against_every_possible_schedule(case, fill, tiers, annual_return):
    pays, caps = case
    room = fill * sum(pay * cap / 100 for pay, cap in zip(pays, caps))
    factors = growth_factors(len(pays), 26, annual_return)
    got = recommend(pays, room, caps, tiers, annual_return=annual_return)
    options = [p for p in itertools.product(*(range(cap + 1) for cap in caps))
               if sum(pay * x / 100 for pay, x in zip(pays, p)) <= room + 1e-6]
    assert tuple(got) in options
    best = max(profit(pays, p, tiers, factors) for p in options)
    slack = 1e-6 if len(set(pays)) == 1 else 1.5 * max(pays) / 100
    assert profit(pays, got, tiers, factors) >= best - slack


def capped_profit(pays, percents, tiers, factors, cap, every):
    """Match plus growth under a cap, with its own arithmetic."""
    total, pay_so_far, put_in, found = 0.0, 0.0, 0.0, 0.0
    for pay, percent, factor in zip(pays, percents, factors):
        counted, given_ = (pay_so_far + pay, put_in + pay * percent / 100) if every else (pay, pay * percent / 100)
        pay_so_far, put_in, due = pay_so_far + pay, put_in + pay * percent / 100, -total if every else 0.0
        for width, rate in tiers:
            due += min(given_, counted * width / 100) * rate
            given_ -= min(given_, counted * width / 100)
        due = max(0.0, min(due, cap - total))
        total += due
        found += due + (pay * percent / 100 + due) * (factor - 1)
    return found


@settings(max_examples=150, deadline=None)
@given(small, st.floats(0, 1.1), st.sampled_from([[(3, 1.0)], [(5, 0.5)], TWO_TIERS, [(1, 2.0), (4, 0.25)]]),
       st.sampled_from([0, 0.07, 0.2]), st.floats(0, 1.2), st.booleans())
@example(([5000.0] * 4, [6, 6, 6, 6]), 0.5, TWO_TIERS, 0.07, 0.6, False)
@example(([5000.0] * 3, [6, 6, 6]), 1.0, TWO_TIERS, 0, 0.5, False)
def test_against_every_possible_schedule_with_a_match_cap(case, fill, tiers, annual_return, share, every):
    pays, caps = case
    room = fill * sum(pay * cap / 100 for pay, cap in zip(pays, caps))
    match_cap = share * sum(pays) * sum(width * rate for width, rate in tiers) / 100
    factors = growth_factors(len(pays), 26, annual_return)
    got = recommend(pays, room, caps, tiers, "every-check" if every else "none", annual_return, match_cap)

    def profit(percents):
        return capped_profit(pays, percents, tiers, factors, match_cap, every)

    options = [p for p in itertools.product(*(range(cap + 1) for cap in caps))
               if sum(pay * x / 100 for pay, x in zip(pays, p)) <= room + 1e-6]
    assert tuple(got) in options
    best = max(options, key=profit)
    # With even pay it may miss the growth on 1% of a paycheck, never match. The first example is such a case.
    slack = 0.01 + max(pays) / 100 * (factors[0] - 1) if len(set(pays)) == 1 else 1.5 * max(pays) / 100
    assert profit(got) >= profit(best) - slack


@given(st.integers(2, 5), st.floats(0, 5), st.integers(1, 7), st.floats(0, 1.1), st.sampled_from([[(3, 1.0)], [(5, 0.5)], TWO_TIERS]),
       st.sampled_from([0, 0.07, 0.2]))
def test_against_every_possible_schedule_when_pay_passes_the_limit(count, under, cap, fill, tiers, annual_return):
    pays = [5000.0] * count
    counted = [5000.0 * min(1, max(0, under - i)) for i in range(count)]  # `under` paychecks fit under the limit
    room = fill * count * 50 * cap
    factors = growth_factors(count, 26, annual_return)
    got = schedules(pays, counted, room, [cap] * count, tiers, "none", factors)["recommended"]

    def match(percents):
        total = []
        for pay, percent in zip(counted, percents):
            left, total = 50 * percent, total + [0]
            for width, rate in tiers:
                total[-1] += min(left, pay * width / 100) * rate
                left -= min(left, pay * width / 100)
        return total

    def profit(percents):
        return sum(m + (50 * p + m) * (f - 1) for p, m, f in zip(percents, match(percents), factors))

    options = [p for p in itertools.product(range(cap + 1), repeat=count) if 50 * sum(p) <= room + 1e-6]
    assert tuple(got) in options
    if min(got) >= min(cap, min_percent(tiers)):  # room for the minimum all year, which must cost no match
        assert sum(match(got)) >= max(sum(match(p)) for p in options) - 1e-6
    else:
        assert profit(got) >= max(profit(p) for p in options) - 1e-6


@given(st.lists(st.floats(100, 50000), min_size=1, max_size=30), st.floats(0, 60000), st.integers(5, 100))
def test_affordable_match_is_never_missed(pays, room, cap):
    got = recommend(pays, room, cap)
    assert sum(pay * p / 100 for pay, p in zip(pays, got)) <= room + 1e-3
    assert max(got) <= cap
    if sum(pays) * min_percent(TWO_TIERS) / 100 <= room:
        assert min(got) >= min_percent(TWO_TIERS)
