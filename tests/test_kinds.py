import itertools

import pytest
from hypothesis import given, settings as hypothesis_settings, strategies as st

from helpers import RETIREMENT, settings
from planner.kinds import Retirement, after_tax_value, best_split, break_even, value_at_retirement
from planner.tax import Tax

NOW = Retirement(0.15, 0)
LATER = Retirement(0.15, 30)
TAX = Tax(0.22, 4000, 0.12)


# Break-even

def test_break_even_is_todays_rate_until_growth_outside_the_plan_is_taxed():
    assert break_even(0.22) == 0.22
    assert break_even(0.22, NOW) == pytest.approx(0.22)
    assert break_even(0.22, LATER) < 0.22
    assert break_even(0.22, Retirement(0.15, 30, gains_tax_rate=0)) == pytest.approx(0.22)


@given(st.floats(0.01, 0.5), st.integers(0, 50), st.floats(-0.02, 0.12), st.floats(0, 0.3))
def test_both_kinds_are_worth_the_same_at_the_break_even(rate, years, growth, gains):
    even = break_even(rate, Retirement(0, years, growth, gains))
    future = Retirement(even, years, growth, gains)
    traditional = future.sheltered * (1 - even) + rate * future.taxable
    assert traditional == pytest.approx(future.sheltered)


def test_losses_outside_the_plan_are_not_taxed():
    falling = Retirement(0.15, 10, -0.05)
    assert falling.taxable == falling.sheltered == pytest.approx(0.95 ** 10)


def test_value_by_hand():
    future = Retirement(0.15, 10, 0.07, 0.15)
    grown = 1.07 ** 10
    assert value_at_retirement(25500, 0, 0, future) == pytest.approx(25500 * grown)
    saved = 4000 * 0.22 + 21500 * 0.12
    assert value_at_retirement(25500, 25500, saved, future) == pytest.approx(
        25500 * grown * 0.85 + saved * (1 + (grown - 1) * 0.85))


# The best split

@pytest.mark.parametrize("rate, expected", [
    (0.05, 25500), (0.0999, 25500), (0.12, 4000), (0.15, 4000), (0.19, 4000), (0.22, 0), (0.35, 0)])
def test_split_follows_the_retirement_rate(rate, expected):
    pays, percents = [2884.62] * 26, [50] * 16 + [39] + [5] * 9
    contributed = sum(pay * p / 100 for pay, p in zip(pays, percents))
    split = best_split(TAX, 0, pays, percents, Retirement(rate, 30))
    total = sum(pay * p / 100 for pay, p in zip(pays, split))
    assert total == pytest.approx(min(expected, contributed), abs=29)
    assert all(a <= b for a, b in zip(split, percents))


def test_traditional_goes_in_the_earliest_paychecks():
    split = best_split(TAX, 0, [2000.0] * 8, [50] * 8, LATER)
    assert split == [50, 50, 50, 50, 0, 0, 0, 0]
    assert best_split(TAX, 3000, [2000.0] * 8, [50] * 8, LATER) == [50] + [0] * 7


@hypothesis_settings(max_examples=60)
@given(st.tuples(st.floats(0, 5000), st.floats(0, 2000)), st.lists(st.tuples(st.sampled_from([2000.0, 3500.0, 9000.0]), st.integers(0, 6)),
                                          min_size=1, max_size=4), st.floats(0, 0.4), st.integers(0, 40))
def test_split_against_every_possible_split(top, checks, rate, years):
    pays, percents = [p for p, _ in checks], [c for _, c in checks]
    (edge, already), future = top, Retirement(rate, years)
    tax = Tax(0.30, edge, 0.15)

    def worth(split):
        dollars = sum(p * c / 100 for p, c in zip(pays, split))
        return value_at_retirement(0, dollars, tax.saved(dollars, already), future)

    got = best_split(tax, already, pays, percents, future)
    best = max(worth(s) for s in itertools.product(*(range(c + 1) for c in percents)))
    assert worth(got) >= best - max(pays) / 100 * future.sheltered


# After-tax

def test_after_tax_growth_is_taxed_unless_converted():
    grown = 1000 * 1.07 ** 30
    assert after_tax_value(1000, True, LATER) == pytest.approx(grown)
    assert after_tax_value(1000, False, LATER) == pytest.approx(grown - (grown - 1000) * 0.15)
    assert after_tax_value(1000, False, NOW) == 1000
    assert after_tax_value(1000, False, Retirement(0.15, 5, -0.1)) == pytest.approx(1000 * 0.9 ** 5)


def test_settings_reach_the_retirement_guess():
    found = settings({**RETIREMENT, "retirement.yearly_return": 5, "retirement.gains_tax_rate": 20}).retirement
    assert found == Retirement(0.15, 30, 0.05, 0.20)
