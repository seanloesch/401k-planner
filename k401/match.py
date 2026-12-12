"""The employer match."""
import re

from k401.errors import EPS, InputError


def min_percent(tiers):
    return sum(width for width, _ in tiers)


def tier_rate(percent, tiers):
    """Match rate on the 1% of pay that starts at `percent`."""
    for width, rate in tiers:
        if percent < width:
            return rate
        percent -= width
    return 0.0


def match_for(pay, contribution, tiers):
    """Match on `contribution` when the formula is applied to `pay` as one period."""
    total = 0.0
    for width, rate in tiers:
        matched = min(contribution, pay * width / 100)
        total += matched * rate
        contribution -= matched
    return total


def compute_match(pays, contributions, tiers, true_up):
    """Return (match paid with each paycheck, true-up paid after year-end)."""
    if true_up == "every-check":
        paid, total, pay_so_far, put_in = [], 0.0, 0.0, 0.0
        for pay, contribution in zip(pays, contributions):
            pay_so_far += pay
            put_in += contribution
            due = max(0.0, match_for(pay_so_far, put_in, tiers) - total)
            paid.append(due)
            total += due
        return paid, 0.0
    paid = [match_for(pay, c, tiers) for pay, c in zip(pays, contributions)]
    if true_up == "year-end":
        return paid, max(0.0, match_for(sum(pays), sum(contributions), tiers) - sum(paid))
    return paid, 0.0


def full_match_checks(pays, contributions, tiers, true_up):
    """How many paychecks earn the whole match when they are paid."""
    need = min_percent(tiers) / 100
    count, pay_so_far, put_in = 0, 0.0, 0.0
    for pay, contribution in zip(pays, contributions):
        if true_up == "every-check":
            pay_so_far += pay
            put_in += contribution
        else:
            pay_so_far, put_in = pay, contribution
        count += put_in >= pay_so_far * need - EPS
    return count
