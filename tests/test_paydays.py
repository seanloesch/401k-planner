from datetime import date, timedelta

import pytest
from hypothesis import given, strategies as st

from planner.paydays import PERIODS, last_weekday, may_be_paid_last_year, paydays


@pytest.mark.parametrize("first, frequency, count, last, following", [
    ("2027-01-15", "biweekly", 26, "2027-12-31", "2028-01-14"),
    ("2027-01-01", "biweekly", 27, "2027-12-31", "2028-01-14"),
    ("2027-01-08", "biweekly", 26, "2027-12-24", "2028-01-07"),
    ("2026-12-18", "biweekly", 1, "2026-12-18", "2027-01-01"),
    ("2027-01-01", "weekly", 53, "2027-12-31", "2028-01-07"),
    ("2027-01-06", "weekly", 52, "2027-12-29", "2028-01-05"),
    ("2028-01-01", "weekly", 53, "2028-12-30", "2029-01-06"),
    ("2028-01-07", "weekly", 52, "2028-12-29", "2029-01-05"),
    ("2027-12-31", "weekly", 1, "2027-12-31", "2028-01-07"),
    ("2027-01-31", "monthly", 12, "2027-12-31", "2028-01-31"),
    ("2027-01-30", "monthly", 12, "2027-12-30", "2028-01-30"),
    ("2027-01-01", "monthly", 12, "2027-12-01", "2028-01-01"),
    ("2027-12-31", "monthly", 1, "2027-12-31", "2028-01-31"),
    ("2027-01-15", "semimonthly", 24, "2027-12-31", "2028-01-15"),
    ("2027-01-31", "semimonthly", 23, "2027-12-31", "2028-01-15"),
    ("2027-01-01", "semimonthly", 24, "2027-12-16", "2028-01-01"),
    ("2027-01-05", "semimonthly", 24, "2027-12-20", "2028-01-05"),
    ("2027-01-20", "semimonthly", 23, "2027-12-20", "2028-01-05")])
def test_known_years(first, frequency, count, last, following):
    days, after = paydays(date.fromisoformat(first), frequency)
    assert (len(days), str(days[0]), str(days[-1]), str(after)) == (count, first, last, following)


@pytest.mark.parametrize("first, frequency, expected", [
    ("2028-01-31", "monthly", [31, 29, 31, 30]),
    ("2027-01-31", "monthly", [31, 28, 31, 30]),
    ("2028-01-30", "monthly", [30, 29, 30, 30]),
    ("2028-02-29", "monthly", [29, 31, 30, 31]),
    ("2027-01-15", "semimonthly", [15, 31, 15, 28]),
    ("2028-02-15", "semimonthly", [15, 29, 15, 31]),
    ("2027-01-14", "semimonthly", [14, 29, 14, 28])])
def test_short_months(first, frequency, expected):
    days, _ = paydays(date.fromisoformat(first), frequency)
    assert [d.day for d in days[:4]] == expected


@given(st.dates(date(2000, 1, 1), date(2100, 12, 31)), st.sampled_from(sorted(PERIODS)))
def test_any_start(first, frequency):
    days, following = paydays(first, frequency)
    assert days[0] == first and following.year == first.year + 1
    assert all(a < b for a, b in zip(days, days[1:] + [following]))
    assert {d.year for d in days} == {first.year}
    assert len(days) <= PERIODS[frequency] + 1


@given(st.dates(date(2000, 1, 1), date(2100, 12, 31)), st.sampled_from([("weekly", 7), ("biweekly", 14)]))
def test_fixed_steps_fill_the_year(first, kind):
    days, following = paydays(first, kind[0])
    assert len(days) == (date(first.year, 12, 31) - first).days // kind[1] + 1
    assert {b - a for a, b in zip(days, days[1:] + [following])} == {timedelta(days=kind[1])}


@pytest.mark.parametrize("day, expected", [
    ("2027-01-01", True),    # holiday
    ("2027-01-02", True),    # Saturday after a Friday holiday
    ("2027-01-03", True),    # Sunday after a Friday holiday
    ("2027-01-04", False),   # Monday, a working day
    ("2023-01-02", True),    # Monday, holiday observed
    ("2022-01-02", True),    # Sunday after a Saturday holiday
    ("2026-01-02", False),   # Friday, a working day
    ("2026-01-03", False),   # Saturday, but Friday the 2nd is a working day
    ("2027-07-01", False), ("2027-12-31", False)])
def test_payday_that_may_move_into_december(day, expected):
    assert may_be_paid_last_year(date.fromisoformat(day)) is expected


@pytest.mark.parametrize("year, expected", [
    (2026, "2026-12-31"),    # Thursday
    (2027, "2027-12-31"),    # Friday
    (2022, "2022-12-30"),    # December 31 is a Saturday
    (2023, "2023-12-29")])   # Sunday
def test_last_weekday(year, expected):
    assert str(last_weekday(year)) == expected
