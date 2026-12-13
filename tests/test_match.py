import pytest
from hypothesis import given, strategies as st

from planner.errors import InputError
from planner.match import (compute_match, eligible_pay, full_match_checks, match_for, min_percent, parse_match,
                        tier_rate)

TWO_TIERS = [(3, 1.0), (2, 0.5)]
THREE_TIERS = [(1, 2.0), (3, 1.0), (4, 0.25)]


@pytest.mark.parametrize("text, tiers, known", [
    ("none", [], True), ("NONE", [], True), ("5%", [(5, 1.0)], False), ("5", [(5, 1.0)], False),
    ("100c:5%", [(5, 1.0)], True), ("50c:6%", [(6, 0.5)], True), ("37.5c:8%", [(8, 0.375)], True),
    ("100c:3%+50c:2%", TWO_TIERS, True), (" 100C:3% + 50c:2% ", TWO_TIERS, True),
    ("200c:1%+100c:3%+25c:4%", THREE_TIERS, True), ("50c:3%+50c:3%", [(3, 0.5), (3, 0.5)], True)])
def test_parse(text, tiers, known):
    assert parse_match(text) == (tiers, known)


@pytest.mark.parametrize("text", [
    "", "abc", "100x3", "100c", "100c:", "100c:3", "c:3%", "0c:5%", "100c:0%", "100c:101%", "0%", "101%", "5.5%",
    "100c:2.5%", "-100c:3%", "50c:3%+100c:2%", "100c:3%+", "100c:3%,50c:2%", "1e5c:3%", "9" * 400 + "%"])
def test_parse_rejects(text):
    with pytest.raises(InputError):
        parse_match(text)


@pytest.mark.parametrize("percent, rate", [(0, 2.0), (1, 1.0), (3, 1.0), (4, 0.25), (7, 0.25), (8, 0.0), (50, 0.0)])
def test_tier_rate(percent, rate):
    assert tier_rate(percent, THREE_TIERS) == rate


@pytest.mark.parametrize("tiers, percent, expected", [
    (TWO_TIERS, 0, 0), (TWO_TIERS, 2, 20), (TWO_TIERS, 3, 30), (TWO_TIERS, 4, 35), (TWO_TIERS, 5, 40),
    (TWO_TIERS, 50, 40), (THREE_TIERS, 1, 20), (THREE_TIERS, 4, 50), (THREE_TIERS, 6, 55), (THREE_TIERS, 9, 60),
    ([], 10, 0)])
def test_match_on_a_thousand(tiers, percent, expected):
    assert match_for(1000, 10 * percent, tiers) == pytest.approx(expected)


# 26 paychecks of 5,000, contributing 1,500 until the limit at paycheck 17, matched 100% on 4%
@pytest.mark.parametrize("true_up, in_year, later", [
    ("none", 3400, 0), ("year-end", 3400, 1800), ("every-check", 5200, 0)])
def test_true_up(true_up, in_year, later):
    paid, after = compute_match([5000.0] * 26, [1500.0] * 17 + [0.0] * 9, [(4, 1.0)], true_up)
    assert (round(sum(paid), 2), round(after, 2)) == (in_year, later)


# The same year with a cap. Each paycheck earns 200, so 3,000 is reached at paycheck 15 and 4,000 never is in the year.
@pytest.mark.parametrize("true_up, cap, in_year, later", [
    ("none", 3000, 3000, 0), ("year-end", 3000, 3000, 0), ("every-check", 3000, 3000, 0),
    ("none", 4000, 3400, 0), ("year-end", 4000, 3400, 600), ("every-check", 4000, 4000, 0),
    ("none", 0, 0, 0), ("year-end", 0, 0, 0), ("every-check", 0, 0, 0), ("year-end", 9000, 3400, 1800)])
def test_match_cap(true_up, cap, in_year, later):
    paid, after = compute_match([5000.0] * 26, [1500.0] * 17 + [0.0] * 9, [(4, 1.0)], true_up, cap)
    assert (round(sum(paid), 2), round(after, 2)) == (in_year, later)
    if true_up == "none" and cap == 3000:
        assert paid[14:16] == [200, 0]


def test_every_check_true_up_catches_up_after_a_slow_start():
    paid, _ = compute_match([1000.0] * 3, [0.0, 0.0, 120.0], [(4, 1.0)], "every-check")
    assert paid == pytest.approx([0, 0, 120])


@pytest.mark.parametrize("pays, before, limit, expected", [
    ([100, 100, 100], 0, 1000, [100, 100, 100]), ([100, 100, 100], 0, 250, [100, 100, 50]),
    ([100, 100, 100], 0, 200, [100, 100, 0]), ([100, 900, 100], 0, 400, [100, 300, 0]),
    ([100, 100], 150, 200, [50, 0]), ([100], 500, 200, [0])])
def test_pay_the_match_may_count(pays, before, limit, expected):
    assert eligible_pay(pays, before, limit) == expected


def test_full_match_checks():
    assert full_match_checks([1000] * 4, [50, 49.99, 50.01, 0], TWO_TIERS, "none") == 2
    assert full_match_checks([1000] * 4, [200, 0, 0, 0], TWO_TIERS, "every-check") == 4
    assert full_match_checks([1000] * 4, [0, 0, 0, 200], TWO_TIERS, "every-check") == 1


def test_full_match_checks_stop_asking_at_the_cap():
    # A full paycheck earns 40. With 60 to pay, the second is owed only 20 and the rest nothing.
    assert full_match_checks([1000] * 4, [50, 50, 0, 0], TWO_TIERS, "none", 60) == 4
    assert full_match_checks([1000] * 4, [20, 50, 50, 0], TWO_TIERS, "none", 60) == 3
    assert full_match_checks([1000] * 4, [20, 0, 0, 0], TWO_TIERS, "none", 60) == 0
    assert full_match_checks([1000] * 4, [50, 0, 0, 10], TWO_TIERS, "every-check", 60) == 2  # 40, 50, 50, 60
    assert full_match_checks([1000] * 4, [50, 0, 0, 0], TWO_TIERS, "none", 0) == 4


pay_lists = st.lists(st.tuples(st.floats(1, 50000), st.integers(0, 80)), min_size=1, max_size=20)
tier_lists = st.lists(st.tuples(st.integers(1, 10), st.integers(1, 200)), max_size=3).map(
    lambda found: [(width, cents / 100) for width, cents in sorted(found, key=lambda t: -t[1])])


@given(pay_lists, tier_lists)
def test_true_ups_never_pay_less_and_agree_with_each_other(checks, tiers):
    pays, put_in = [p for p, _ in checks], [p * c / 100 for p, c in checks]
    none = sum(compute_match(pays, put_in, tiers, "none")[0])
    paid, later = compute_match(pays, put_in, tiers, "year-end")
    yearly = match_for(sum(pays), sum(put_in), tiers)
    assert none <= yearly + 1e-6
    assert sum(paid) + later == pytest.approx(max(none, yearly))
    assert sum(compute_match(pays, put_in, tiers, "every-check")[0]) >= yearly - 1e-6


@given(pay_lists, tier_lists, st.floats(0, 20000), st.sampled_from(["none", "year-end", "every-check"]))
def test_a_cap_only_cuts_the_match_off(checks, tiers, cap, true_up):
    pays, put_in = [p for p, _ in checks], [p * c / 100 for p, c in checks]
    free, free_later = compute_match(pays, put_in, tiers, true_up)
    paid, later = compute_match(pays, put_in, tiers, true_up, cap)
    assert sum(paid) + later == pytest.approx(min(cap, sum(free) + free_later))
    total = 0
    for got, uncapped in zip(paid, free):  # paid in the same order until the cap is reached
        if true_up != "every-check":
            assert got == pytest.approx(min(uncapped, cap - total))
        total += got


@given(st.floats(1, 50000), st.floats(0, 50000), tier_lists)
def test_match_is_capped_by_its_formula(pay, contribution, tiers):
    most = sum(pay * width / 100 * rate for width, rate in tiers)
    assert 0 <= match_for(pay, contribution, tiers) <= most + 1e-6
    if contribution >= pay * min_percent(tiers) / 100:
        assert match_for(pay, contribution, tiers) == pytest.approx(most)
