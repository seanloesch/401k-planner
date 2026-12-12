"""The employer match."""
import re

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


def eligible_pay(pays, before, limit):
    """The part of each paycheck the match may count, once pay so far this year reaches the IRS limit."""
    found = []
    for pay in pays:
        found.append(min(pay, max(0.0, limit - before)))
        before += pay
    return found
