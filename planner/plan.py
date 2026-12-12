"""Puts the pieces together into one plan."""
from itertools import groupby

from planner.errors import EPS
from planner.kinds import after_tax_value, best_split, break_even, value_at_retirement
from planner.match import compute_match, eligible_pay, full_match_checks, min_percent
from planner.paydays import may_be_paid_last_year
from planner.schedule import allocate, bonus_pay, earliest, growth_factors, regular_pay, schedules
from planner.tax import take_home


def dollars(pays, percents):
    return [pay * p / 100 for pay, p in zip(pays, percents)]


def wages_so_far(s):
    """Pay before the first paycheck in the plan, assuming the current salary since January."""
    return max(0, s.periods - s.left) * s.salary / s.periods


def cash_left(s, pay, traditional, taxed):
    """Take-home after contributing these percents of one paycheck."""
    return take_home(s.stub, s.tax, s.salary / s.periods, s.periods, pay, pay * traditional / 100, pay * taxed / 100)


def most_percent(s, pay, traditional, taxed, pretax):
    """The most that can be added to one paycheck's percents and still leave the minimum take-home."""
    spare = s.max_percent - traditional - taxed
    if s.stub is None:
        return spare
    return next((p for p in range(spare, 0, -1) if cash_left(s, pay, traditional + p * pretax, taxed + p * (not pretax))
                 >= s.stub.minimum - EPS), 0)


def compare_kinds(s, contributed, chosen):
    """What traditional saves now, when it wins, and what each choice is worth in retirement."""
    slices = [{"dollars": round(size, 2), "saves_percent": round(rate * 100, 2),
               "break_even_percent": round(break_even(rate, s.retirement) * 100, 2)}
              for size, rate in s.tax.slices(contributed, s.traditional_so_far)]
    choices = []
    for name, traditional in [("all Roth", 0.0), ("all traditional", contributed)] + [("this plan", chosen)] * bool(s.type):
        saved = s.tax.saved(traditional, s.traditional_so_far)
        choices.append({
            "choice": name, "traditional": round(traditional, 2), "tax_saved_this_year": round(saved, 2),
            "value_at_retirement": round(value_at_retirement(contributed, traditional, saved, s.retirement), 2)
            if s.retirement else None})
    return {"slices": slices, "choices": choices}


def find_warnings(s, pays, eligible, caps, contributions, after_tax):
    found = []
    total_in = sum(contributions)
    room = s.irs_max - s.contributed_so_far
    if room < -EPS:
        found.append(f"You are ${-room:,.2f} over the IRS maximum. Ask the plan to return "
                     "the excess by April 15 of next year, or it can be taxed twice.")
    elif sum(dollars(pays, caps)) < room - EPS:
        found.append(f"The IRS maximum is out of reach: ${room - total_in:,.2f} of room goes unused even at the "
                     "most each paycheck allows.")
    if s.yearly_return < 0:
        found.append("The schedule is not changed for a falling year, because you cannot know one is "
                     "coming. The comparison shows how it would do if one did.")
    for day in (s.dates[0], s.following_payday) if s.dates else ():
        if may_be_paid_last_year(day):
            found.append(f"The {day} payday may be paid in December because of the holiday or "
                         f"weekend. If so, it counts toward {day.year - 1}. Ask payroll.")
    if s.stub:
        short = sum(cash_left(s, pay, 0, 0) < s.stub.minimum - EPS for pay in pays)
        if short:
            found.append(f"{short} of {s.left} paychecks are below your take-home minimum even with no contribution.")
    if s.tiers:
        need = min_percent(s.tiers)
        if s.true_up == "every-check":
            short = total_in < sum(eligible) * need / 100 - EPS
        else:
            short = full_match_checks(eligible, contributions, s.tiers, s.true_up) < len(pays)
        if short and min(caps) < need:
            found.append(f"Some paychecks cannot give {need}% and still leave your take-home minimum, "
                         "so part of the match is lost.")
        elif short and sum(eligible) * need / 100 <= room:
            found.append("Some match is skipped on purpose: at this assumed return, investing "
                         "earlier is worth more than the match.")
        elif short:
            found.append(f"Not enough room is left to contribute {need}% of every paycheck, "
                         "so part of the match is lost.")
        if s.true_up == "year-end":
            found.append("A year-end true-up may be paid only if you are still employed then. "
                         "This schedule does not rely on it, even if stopping early shows "
                         "slightly more profit.")
        if s.true_up != "none" and s.contributed_so_far > 0:
            found.append("True-up figures cover the remaining paychecks only; contributions "
                         "already made are not credited toward the match.")
        if sum(eligible) < sum(pays) - EPS:
            found.append("Your pay passes the IRS compensation limit, so the match shown stops there. Plans "
                         "differ on when that happens; the schedule keeps the minimum going all year.")
    if s.after_tax and sum(after_tax) < s.after_tax - max(pays) / 100:
        found.append(f"Only ${sum(after_tax):,.2f} of the ${s.after_tax:,.2f} in after-tax contributions fits.")
    return found


def build_plan(s):
    pays = [regular + bonus for regular, bonus in zip(regular_pay(s.salary, s.periods, s.left, s.raises),
                                                      bonus_pay(s.left, s.bonuses))]
    eligible = eligible_pay(pays, wages_so_far(s), s.pay_limit)
    # Worked out as Roth unless everything is traditional. A split can only leave more than that.
    caps = [most_percent(s, pay, 0, 0, s.type == "traditional") for pay in pays]
    factors = growth_factors(s.left, s.periods, s.yearly_return)
    options = schedules(pays, max(0.0, s.irs_max - s.contributed_so_far), caps, s.tiers, s.true_up,
                        growth_factors(s.left, s.periods, max(0.0, s.yearly_return)))

    comparison = []
    for name, percents in options.items():
        put_in = dollars(pays, percents)
        paid, later = compute_match(eligible, put_in, s.tiers, s.true_up)
        invested = [c + m for c, m in zip(put_in, paid)] if s.rate_known else put_in
        growth = sum(x * (factor - 1) for x, factor in zip(invested, factors))
        comparison.append({
            "schedule": name,
            "contributed": round(sum(put_in), 2),
            "match": round(sum(paid), 2) if s.rate_known else None,
            "true_up_after_year_end": round(later, 2) if s.rate_known else None,
            "full_match_paychecks": full_match_checks(eligible, put_in, s.tiers, s.true_up) if s.tiers else None,
            "growth_by_year_end": round(growth, 2),
            "profit": round(sum(paid) + later + growth, 2) if s.rate_known else None,
        })

    percents = options["recommended"]
    contributions = dollars(pays, percents)
    paid, later = compute_match(eligible, contributions, s.tiers, s.true_up)

    traditional = percents if s.type == "traditional" else [0] * s.left
    if s.type == "best":
        traditional = best_split(s.tax, s.traditional_so_far, pays, percents, s.retirement)
    kinds = compare_kinds(s, sum(contributions), sum(dollars(pays, traditional))) if s.tax else None

    after_tax = [0] * s.left
    if s.after_tax:
        matched = s.matched_so_far + (sum(paid) + later if s.rate_known else 0.0)
        room = s.total_limit - s.contributed_so_far - sum(contributions) - matched
        spare = [most_percent(s, pay, pre, p - pre, False) for pay, p, pre in zip(pays, percents, traditional)]
        after_tax = allocate(pays, max(0.0, min(s.after_tax, room)), spare, earliest)
    extra = dollars(pays, after_tax)

    def day_of(n):
        return s.dates[n - 1].isoformat() if s.dates else None

    rows, running = [], s.contributed_so_far
    for i, pay in enumerate(pays):
        running += contributions[i]
        rows.append({
            "paycheck": i + 1, "date": day_of(i + 1), "gross": round(pay, 2),
            "percent": percents[i], "traditional_percent": traditional[i] if s.type else None,
            "roth_percent": percents[i] - traditional[i] if s.type else None, "after_tax_percent": after_tax[i],
            "contribution": round(contributions[i], 2), "after_tax_contribution": round(extra[i], 2),
            "match": round(paid[i], 2) if s.rate_known else None,
            "total_for_year": round(running, 2), "gross_left": round(pay - contributions[i] - extra[i], 2),
            "take_home": round(cash_left(s, pay, traditional[i], percents[i] - traditional[i] + after_tax[i]), 2)
            if s.stub else None})
    elections, start = [], 1
    for (percent, pre, post), group in groupby(zip(percents, traditional, after_tax)):
        last = start + len(list(group)) - 1
        elections.append({"first": start, "last": last, "percent": percent,
                          "traditional_percent": pre if s.type else None,
                          "roth_percent": percent - pre if s.type else None, "after_tax_percent": post,
                          "first_date": day_of(start), "last_date": day_of(last)})
        start = last + 1
    return {
        "irs_max": s.irs_max, "already_contributed": s.contributed_so_far,
        "unused_room": round(max(0.0, s.irs_max - running), 2), "true_up": s.true_up,
        "yearly_return_percent": round(s.yearly_return * 100, 6), "elections": elections, "paychecks": rows,
        "comparison": comparison, "kinds": kinds,
        "retirement_tax_percent": round(s.retirement.tax_rate * 100, 6) if s.retirement else None,
        "after_tax": {"contributed": round(sum(extra), 2), "value_at_retirement": round(
            after_tax_value(sum(extra), s.after_tax_converted_to_roth, s.retirement), 2) if s.retirement else None}
        if s.after_tax else None,
        "warnings": find_warnings(s, pays, eligible, caps, contributions, extra)}
