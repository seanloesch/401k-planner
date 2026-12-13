"""The employer match."""
import re
from math import inf

from planner.errors import EPS, InputError


def parse_match(text, name="match"):
    """Return (tiers, rate_known). Each tier is (percent of pay, match rate)."""
    text = str(text).replace(" ", "").lower()
    if text == "none":
        return [], True
    if re.fullmatch(r"\d{1,9}%?", text):
        return [(tier_width(text.rstrip("%"), name), 1.0)], False
    tiers = []
    for part in text.split("+"):
        found = re.fullmatch(r"(\d{1,9}(?:\.\d{1,9})?)c:(\d{1,9})%", part)
        if not found:
            raise InputError(f"{name} must look like 100c:3%+50c:2%, 5%, or none; got '{text}'")
        cents, width = found.groups()
        tiers.append((tier_width(width, name), float(cents) / 100))
    rates = [rate for _, rate in tiers]
    if min(rates) == 0:
        raise InputError(f"{name}: cents must be above zero")
    if rates != sorted(rates, reverse=True):
        raise InputError(f"{name}: cents must not rise, for example 100c:3%+50c:2%")
    return tiers, True


def tier_width(text, name):
    if not 1 <= int(text) <= 100:
        raise InputError(f"{name}: percent of pay must be 1-100, got {text}")
    return int(text)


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


def compute_match(pays, contributions, tiers, true_up, cap=inf):
    """Return (match paid with each paycheck, true-up paid after year-end). cap is the most the plan still pays."""
    paid, total, pay_so_far, put_in = [], 0.0, 0.0, 0.0
    for pay, contribution in zip(pays, contributions):
        if true_up == "every-check":
            pay_so_far += pay
            put_in += contribution
            due = match_for(pay_so_far, put_in, tiers) - total
        else:
            due = match_for(pay, contribution, tiers)
        paid.append(max(0.0, min(due, cap - total)))
        total += paid[-1]
    if true_up == "year-end":
        return paid, max(0.0, min(cap, match_for(sum(pays), sum(contributions), tiers)) - total)
    return paid, 0.0


def full_match_checks(pays, contributions, tiers, true_up, cap=inf):
    """How many paychecks earn all the match on offer when they are paid. Past the cap, none is on offer."""
    count, total, pay_so_far = 0, 0.0, 0.0
    for pay, got in zip(pays, compute_match(pays, contributions, tiers, true_up, cap)[0]):
        every = true_up == "every-check"
        pay_so_far = pay_so_far + pay if every else pay
        offered = min(cap, (0.0 if every else total) + match_for(pay_so_far, pay_so_far, tiers))
        total += got
        count += total >= offered - EPS
    return count


def eligible_pay(pays, before, limit):
    """The part of each paycheck the match may count, once pay so far this year reaches the IRS limit."""
    found = []
    for pay in pays:
        found.append(min(pay, max(0.0, limit - before)))
        before += pay
    return found
