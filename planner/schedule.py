"""How much of each paycheck to contribute."""
from math import inf

from planner.errors import EPS
from planner.match import compute_match, match_for, min_percent, tier_rate

WORTH_A_CHANGE = 5.0  # dollars a schedule must gain before it asks you to set your percent one more time


def regular_pay(salary, periods, left, raises=()):
    """Gross amount of each remaining paycheck before bonuses. Raises are (paycheck number, yearly salary)."""
    pays = [salary / periods] * left
    for n, new in sorted(raises):
        pays[n - 1:] = [new / periods] * (left - n + 1)
    return pays


def bonus_pay(left, bonuses=()):
    pays = [0.0] * left
    for n, amount in bonuses:
        pays[n - 1] += amount
    return pays


def in_order(pays, caps, priority):
    """Every 1% slice of every paycheck as (check_index, percent), lowest priority(check_index, percent) first."""
    return sorted(((i, p) for i in range(len(pays)) for p in range(caps[i])), key=lambda slot: priority(*slot))


def fill(pays, room, slots, percents=None):
    """Hand out slices in the order given while they fit in `room`, on top of `percents`."""
    percents = list(percents or [0] * len(pays))
    room -= sum(pay * p / 100 for pay, p in zip(pays, percents))
    for i, p in slots:
        cost = pays[i] / 100
        if p == percents[i] and cost <= room + EPS:
            percents[i] += 1
            room -= cost
    return percents


def allocate(pays, room, caps, priority):
    """Hand out 1% slices of paychecks in priority order while they fit in `room`.

    caps is the most percent each paycheck may give.
    """
    return fill(pays, room, in_order(pays, caps, priority))


def earliest(i, p):
    return (i, p)


def changes(percents):
    """How many times the percent has to be set again after the first paycheck."""
    return sum(a != b for a, b in zip(percents, percents[1:]))


def growth_factors(count, periods, annual_return):
    """What $1 invested at each remaining paycheck is worth at the last one."""
    return [(1 + annual_return) ** ((count - 1 - i) / periods) for i in range(count)]


def schedules(pays, eligible, room, caps, tiers, true_up, factors, match_cap=inf):
    """The recommended percents, and two alternatives to compare against.

    eligible is the part of each paycheck the match may count. match_cap is the most match the plan still pays.
    """
    # With room for the match minimum on every paycheck, pay past the IRS limit is valued as if it were matched,
    # in case the plan applies the limit to each paycheck. That is only a hedge, so it does not get scarce room.
    need = min_percent(tiers)
    if sum(pay * min(need, cap) for pay, cap in zip(pays, caps)) / 100 <= room + EPS:
        eligible = pays
    # An every-check true-up pays the match whatever the timing, so only growth matters. A year-end one is not
    # relied on.
    every = tiers and true_up == "every-check"

    def match(percents):
        put_in = [pay * p / 100 for pay, p in zip(pays, percents)]
        return put_in, compute_match(eligible, put_in, tiers, "every-check" if every else "none", match_cap)[0]

    def profit(percents):
        return round(sum(m + (c + m) * (f - 1) for c, m, f in zip(*match(percents), factors)), 2)

    def search(limit):
        """The most profit found when paycheck i can earn at most limit[i] of match."""
        def most_profit(i, p):
            # Year-end value of $1 put here: the dollar plus its match, both grown.
            rate, step = tier_rate(p, tiers), pays[i] / 100
            if eligible[i] != pays[i] or limit[i] < inf:
                low, high = (min(limit[i], match_for(eligible[i], step * q, tiers)) for q in (p, p + 1))
                rate = round((high - low) / step, 9)  # equal rates must tie, to stay in paycheck order
            return (-(1 + rate) * factors[i], i, p)

        slots = in_order(pays, caps, most_profit if tiers and not every else earliest)
        best = fill(pays, room, slots)
        # With uneven pay a slice that did not fit can be worth more than the smaller ones that did. So give each
        # paycheck its next percent first, and keep what earns more, or enough more to be worth one more change.
        improved = True
        while improved:
            improved = False
            for i in range(len(pays)):
                first = [0] * i + [best[i] + 1] + [0] * (len(pays) - i - 1)
                if best[i] < caps[i] and pays[i] * first[i] / 100 <= room + EPS:
                    trial = fill(pays, room, slots, first)
                    if profit(trial) > profit(best) + WORTH_A_CHANGE * (changes(trial) > changes(best)):
                        best, improved = trial, True
        return best

    best = search([inf] * len(pays))
    if sum(paid := match(best)[1]) >= match_cap - EPS:
        # Past the cap no paycheck earns match, so nothing is held back for it.
        last = max((i for i, m in enumerate(paid) if m > EPS), default=0)
        best = max(search([inf] * last + [paid[last]] + [0.0] * (len(pays) - last - 1)), best, key=profit)

    def level(i, p):
        return (p, i)

    options = {"recommended": best, "maximum then zero": allocate(pays, room, caps, earliest),
               "even": allocate(pays, room, caps, level)}
    options["recommended"] = max(options.values(), key=profit)
    return options
