"""How much of each paycheck to contribute."""
from planner.errors import EPS
from planner.match import tier_rate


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


def allocate(pays, room, caps, priority):
    """Hand out 1% slices of paychecks in priority order while they fit in `room`.

    caps is the most percent each paycheck may give.
    priority(check_index, percent) returns a sort key; the lowest goes first.
    """
    slots = sorted(((i, p) for i in range(len(pays)) for p in range(caps[i])),
                   key=lambda slot: priority(*slot))
    percents = [0] * len(pays)
    for i, p in slots:
        cost = pays[i] / 100
        if p == percents[i] and cost <= room + EPS:
            percents[i] += 1
            room -= cost
    return percents


def earliest(i, p):
    return (i, p)


def growth_factors(count, periods, annual_return):
    """What $1 invested at each remaining paycheck is worth at the last one."""
    return [(1 + annual_return) ** ((count - 1 - i) / periods) for i in range(count)]


def schedules(pays, room, caps, tiers, true_up, factors):
    """The recommended percents, and two alternatives to compare against."""
    def most_profit(i, p):
        # Year-end value of $1 put here: the dollar plus its match, both grown.
        return (-(1 + tier_rate(p, tiers)) * factors[i], i, p)

    def level(i, p):
        return (p, i)

    # An every-check true-up pays the match whatever the timing, so only growth matters.
    match_depends_on_timing = tiers and true_up != "every-check"
    return {
        "recommended": allocate(pays, room, caps, most_profit if match_depends_on_timing else earliest),
        "maximum then zero": allocate(pays, room, caps, earliest),
        "even": allocate(pays, room, caps, level),
    }
