import itertools

import pytest
from hypothesis import given, strategies as st

from planner.match import compute_match, min_percent
from planner.schedule import allocate, bonus_pay, earliest, growth_factors, regular_pay, schedules

TWO_TIERS = [(3, 1.0), (2, 0.5)]


def recommend(pays, room, cap, tiers=TWO_TIERS, true_up="none", annual_return=0.07):
    caps = cap if isinstance(cap, list) else [cap] * len(pays)
    return schedules(pays, pays, room, caps, tiers, true_up, growth_factors(len(pays), 26, annual_return))["recommended"]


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
