"""Worked examples use the IRS figures for 2027, single: 16,600 standard deduction, 12% from 12,800, 22% from 52,025."""
import pytest
from hypothesis import given, strategies as st

from planner.tax import PAYROLL_RATE, Stub, Tax, take_home

TAX = Tax(0.22, 6375, 0.12)
PAY = 75000 / 26


@pytest.mark.parametrize("traditional, already, expected", [
    (0, 0, []), (3000, 0, [(3000, 0.22)]), (6375, 0, [(6375, 0.22)]), (10000, 0, [(6375, 0.22), (3625, 0.12)]),
    (10000, 6000, [(375, 0.22), (9625, 0.12)]), (10000, 6375, [(10000, 0.12)]), (10000, 9000, [(10000, 0.12)])])
def test_slices(traditional, already, expected):
    assert TAX.slices(traditional, already) == expected
    assert TAX.saved(traditional, already) == pytest.approx(sum(size * rate for size, rate in expected))


def test_one_rate_covers_everything():
    assert Tax(0.22).slices(1e6) == [(1e6, 0.22)]


# 75,000 a year, paid every two weeks, 2,884.62 a paycheck. Publication 15-T withholding by hand:
#   5% Roth:          75,000 less 16,600 = 58,400; 5,987 + 22% of 6,375 = 7,389.50; / 26 = 284.21
#   50% traditional:  37,500 less 16,600 = 20,900; 1,280 + 12% of 8,100 = 2,252; / 26 = 86.62
#   Social Security and Medicare either way: 7.65% of 2,884.62 = 220.67
@pytest.mark.parametrize("traditional, roth, expected", [
    (0, 0.05, 2235.51), (0, 0.50, 2884.62 - 1442.31 - 284.21 - 220.67),
    (0.50, 0, 2884.62 - 1442.31 - 86.62 - 220.67), (0, 0, 2884.62 - 284.21 - 220.67)])
@pytest.mark.parametrize("stub", [Stub(2235.51, 0.05), Stub(1135.02, 0.50, "traditional"), Stub(937.43, 0.50)])
def test_any_stub_gives_the_irs_answer(stub, traditional, roth, expected):
    assert take_home(stub, TAX, PAY, 26, PAY, PAY * traditional, PAY * roth) == pytest.approx(expected, abs=0.03)


def test_bonus_and_pay_cut_are_taxed_at_the_top_rate():
    stub = Stub(2235.51, 0.05)
    usual = take_home(stub, TAX, PAY, 26, PAY, 0, 0)
    for change in (1000, -500):
        assert take_home(stub, TAX, PAY, 26, PAY + change, 0, 0) - usual == pytest.approx(change * (1 - 0.22 - PAYROLL_RATE))


def test_traditional_from_a_bonus_saves_the_top_rate():
    stub = Stub(2000, 0)
    roth, traditional = (take_home(stub, TAX, 2500, 26, 5000, t, 1000 - t) for t in (0, 1000))
    assert traditional - roth == pytest.approx(TAX.saved(500 * 26) / 26 + 500 * 0.22)


shares = st.floats(0, 1)


@given(st.floats(100, 20000), st.floats(0.1, 5), shares, shares, st.sampled_from([12, 24, 26, 52]),
       st.sampled_from([TAX, Tax(0.3), Tax(0), Tax(0.4, 0, 0.1)]))
def test_rules_that_always_hold(usual, size, low, high, periods, tax):
    stub, gross = Stub(usual * 0.6, 0.05), usual * size
    low, high = sorted((low * gross, high * gross))

    def left(traditional, roth):
        return take_home(stub, tax, usual, periods, gross, traditional, roth)

    assert left(high, 0) >= left(0, high) - 1e-6       # traditional never leaves less than Roth
    assert left(high, 0) <= left(low, 0) + 1e-6        # contributing more never leaves more
    assert left(0, low) - left(0, high) == pytest.approx(high - low, abs=1e-6)
