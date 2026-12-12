"""How much of each paycheck to contribute."""
from k401.errors import EPS, InputError
from k401.match import tier_rate


def build_paychecks(income, periods, left, bonuses=(), raises=()):
    """Gross amount of each remaining paycheck. Bonus and raise positions start at 1."""
    for name, items in (("bonus", bonuses), ("raise", raises)):
        for n, _ in items:
            if not 1 <= n <= left:
                raise InputError(f"--{name} paycheck {n} is outside 1-{left}")
    pays = [income / periods] * left
    for n, salary in sorted(raises, key=lambda item: item[0]):
        pays[n - 1:] = [salary / periods] * (left - n + 1)
    for n, amount in bonuses:
        pays[n - 1] += amount
    return pays


def allocate(pays, room, max_pct, priority):
    """Hand out 1% slices of paychecks in priority order while they fit in `room`.

    priority(check_index, percent) returns a sort key; the lowest goes first.
    """
    slots = sorted(((i, p) for i in range(len(pays)) for p in range(max_pct)),
                   key=lambda slot: priority(*slot))
    percents = [0] * len(pays)
    for i, p in slots:
        cost = pays[i] / 100
        if p == percents[i] and cost <= room + EPS:
            percents[i] += 1
            room -= cost
    return percents


def growth_factors(count, periods, annual_return):
    """What $1 invested at each remaining paycheck is worth at the last one."""
    return [(1 + annual_return) ** ((count - 1 - i) / periods) for i in range(count)]


def schedules(pays, room, max_pct, tiers, true_up, factors):
    """The recommended percents, and two alternatives to compare against."""
    def earliest(i, p):
        return (i, p)

    def most_profit(i, p):
        # Year-end value of $1 put here: the dollar plus its match, both grown.
        return (-(1 + tier_rate(p, tiers)) * factors[i], i, p)

    def level(i, p):
        return (p, i)

    # An every-check true-up pays the match whatever the timing, so only growth matters.
    match_depends_on_timing = tiers and true_up != "every-check"
    return {
        "recommended": allocate(pays, room, max_pct, most_profit if match_depends_on_timing else earliest),
        "maximum then zero": allocate(pays, room, max_pct, earliest),
        "even": allocate(pays, room, max_pct, level),
    }
