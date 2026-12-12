"""Puts the pieces together into one plan."""
from itertools import groupby

from k401.errors import EPS
from k401.match import compute_match, full_match_checks, min_percent
from k401.paydays import PERIODS, may_be_paid_last_year
from k401.schedule import build_paychecks, growth_factors, schedules


def find_warnings(a, pays, contributions):
    found = []
    total_pay, total_in = sum(pays), sum(contributions)
    room = a.irs_max - a.ytd
    if room < -EPS:
        found.append(f"You are ${-room:,.2f} over the IRS maximum. Ask the plan to return "
                     "the excess by April 15 of next year, or it can be taxed twice.")
    elif total_pay * a.max_pct / 100 < room - EPS:
        found.append(f"The IRS maximum is out of reach: even at {a.max_pct}% of every paycheck, "
                     f"${room - total_in:,.2f} of room goes unused.")
    if a.annual_return < 0:
        found.append("The schedule is not changed for a falling year, because you cannot know one is "
                     "coming. The comparison shows how it would do if one did.")
    if a.dates:
        for day in (a.dates[0], a.following_payday):
            if may_be_paid_last_year(day):
                found.append(f"The {day} payday may be paid in December because of the holiday or "
                             f"weekend. If so, it counts toward {day.year - 1}. Ask payroll.")
    if a.tiers:
        need = min_percent(a.tiers)
        if a.true_up == "every-check":
            short = total_in < total_pay * need / 100 - EPS
        else:
            short = full_match_checks(pays, contributions, a.tiers, a.true_up) < len(pays)
        if short and total_pay * need / 100 <= room:
            found.append("Some match is skipped on purpose: at this assumed return, investing "
                         "earlier is worth more than the match.")
        elif short:
            found.append(f"Not enough room is left to contribute {need}% of every paycheck, "
                         "so part of the match is lost.")
        if a.true_up == "year-end":
            found.append("A year-end true-up may be paid only if you are still employed then. "
                         "This schedule does not rely on it, even if stopping early shows "
                         "slightly more profit.")
        if a.true_up != "none" and a.ytd > 0:
            found.append("True-up figures cover the remaining paychecks only; contributions "
                         "already made are not credited toward the match.")
    return found


def build_plan(a):
    periods = PERIODS[a.frequency]
    pays = build_paychecks(a.income, periods, a.left, a.bonus, a.raises)
    factors = growth_factors(a.left, periods, a.annual_return / 100)
    options = schedules(pays, max(0.0, a.irs_max - a.ytd), a.max_pct, a.tiers, a.true_up,
                        growth_factors(a.left, periods, max(0.0, a.annual_return) / 100))

    comparison = []
    for name, percents in options.items():
        put_in = [pay * p / 100 for pay, p in zip(pays, percents)]
        paid, after = compute_match(pays, put_in, a.tiers, a.true_up)
        match = sum(paid) + after
        invested = [c + m for c, m in zip(put_in, paid)] if a.rate_known else put_in
        growth = sum(x * (factor - 1) for x, factor in zip(invested, factors))
        comparison.append({
            "schedule": name,
            "contributed": round(sum(put_in), 2),
            "match": round(sum(paid), 2) if a.rate_known else None,
            "true_up_after_year_end": round(after, 2) if a.rate_known else None,
            "full_match_paychecks":
                full_match_checks(pays, put_in, a.tiers, a.true_up) if a.tiers else None,
            "growth_by_year_end": round(growth, 2),
            "profit": round(match + growth, 2) if a.rate_known else None,
        })

    percents = options["recommended"]
    contributions = [pay * p / 100 for pay, p in zip(pays, percents)]
    paid, _ = compute_match(pays, contributions, a.tiers, a.true_up)

    def day_of(n):
        return a.dates[n - 1].isoformat() if a.dates else None

    rows, running = [], a.ytd
    for i, (pay, pct, put_in, match) in enumerate(zip(pays, percents, contributions, paid), 1):
        running += put_in
        rows.append({"paycheck": i, "date": day_of(i), "gross": round(pay, 2), "percent": pct,
                     "contribution": round(put_in, 2),
                     "match": round(match, 2) if a.rate_known else None,
                     "total_for_year": round(running, 2), "gross_left": round(pay - put_in, 2)})
    elections, start = [], 1
    for pct, group in groupby(percents):
        size = len(list(group))
        elections.append({"first": start, "last": start + size - 1, "percent": pct,
                          "first_date": day_of(start), "last_date": day_of(start + size - 1)})
        start += size
    return {"irs_max": a.irs_max, "already_contributed": a.ytd,
            "unused_room": round(max(0.0, a.irs_max - running), 2), "true_up": a.true_up,
            "annual_return_percent": a.annual_return, "elections": elections,
            "paychecks": rows, "comparison": comparison,
            "warnings": find_warnings(a, pays, contributions)}
