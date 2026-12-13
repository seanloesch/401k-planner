"""Puts the pieces together into one plan."""
from datetime import date
from itertools import groupby
from math import inf

from planner.errors import EPS
from planner.kinds import after_tax_value, best_split, break_even, value_at_retirement
from planner.match import compute_match, eligible_pay, full_match_checks, min_percent
from planner.paydays import may_be_paid_last_year
from planner.schedule import allocate, bonus_pay, earliest, fill, growth_factors, in_order, regular_pay, schedules
from planner.tax import take_home


def dollars(pays, percents):
    return [pay * p / 100 for pay, p in zip(pays, percents)]


def wages_so_far(s):
    """Pay before the first paycheck in the plan. Without paid_so_far, the current salary since January."""
    return max(0, s.periods - s.left) * s.salary / s.periods if s.paid_so_far is None else s.paid_so_far


def cash_left(s, pay, traditional, taxed):
    """Take-home after contributing these percents of one paycheck."""
    return take_home(s.stub, s.tax, s.salary / s.periods, s.periods, pay, pay * traditional / 100, pay * taxed / 100)


def most_percent(s, pay, traditional, taxed, pretax):
    """The most that can be added to one paycheck's percents and still leave the minimum take-home.

    pretax is how many of the added percents may be traditional. They come first.
    """
    spare = s.max_percent - traditional - taxed
    if s.stub is None:
        return spare
    return next((p for p in range(spare, 0, -1) if cash_left(
        s, pay, traditional + min(p, pretax), taxed + max(0, p - pretax)) >= s.stub.minimum - EPS), 0)


def compare_kinds(s, contributed, allowed, chosen, held_back, roth_fits):
    """What traditional saves now, when it wins, and what each choice is worth in retirement.

    allowed: the most of `contributed` that may be traditional. held_back: take-home pay, not the IRS maximum, limits
    contributions, so the tax traditional saves can go into the plan. roth_fits: as many dollars, all Roth, would
    still leave the minimum take-home.
    """
    slices = [{"dollars": round(size, 2), "saves_percent": round(rate * 100, 2),
               "break_even_percent": round(break_even(rate, None if held_back else s.retirement) * 100, 2)}
              for size, rate in s.tax.slices(allowed, s.traditional_so_far)]
    choices = []
    for name, traditional in ([("all Roth", 0.0)] * roth_fits
                              + [("all traditional" if allowed == contributed else "most traditional allowed", allowed)]
                              + [("this plan", chosen)] * bool(s.type)):
        saved = s.tax.saved(traditional, s.traditional_so_far)
        choices.append({
            "choice": name, "traditional": round(traditional, 2), "tax_saved_this_year": round(saved, 2),
            "value_at_retirement": round(value_at_retirement(contributed, traditional, saved, s.retirement), 2)
            if s.retirement else None})
    return {"slices": slices, "choices": choices}


def find_warnings(s, pays, eligible, caps, widest, contributions, unused, after_tax, match_left, matched, today):
    """caps: the most each paycheck gives in this plan. widest: the most it could give as traditional."""
    found = []
    if s.dates and s.dates[0].year < today.year:
        found.append(f"pay.next_payday {s.dates[0]} is in a past year, so this plan is for {s.dates[0].year}.")
    for name, value in (("growth", s.yearly_return), ("retirement", s.retirement.yearly_return if s.retirement else 0)):
        if 0 < abs(value) < 0.01:
            found.append(f"{name}.yearly_return is {value * 100:g}%. If you meant {value * 1e4:g}%, "
                         f"write {value * 1e4:g}.")
    total_in = sum(contributions)
    room = s.irs_max - s.contributed_so_far
    if room < -EPS:
        found.append(f"You are ${-room:,.2f} over the IRS maximum. Ask the plan to return "
                     "the excess by April 15 of next year, or it can be taxed twice.")
    elif sum(dollars(pays, caps)) < sum(dollars(pays, widest)) - EPS and sum(dollars(pays, caps)) < room - EPS:
        found.append(f"${unused:,.2f} of room goes unused on purpose. More fits under your take-home minimum "
                     "only as traditional, and by your retirement guess that is worth less.")
    elif sum(dollars(pays, caps)) < room - EPS:
        found.append(f"The IRS maximum is out of reach: ${unused:,.2f} of room goes unused even at the "
                     "most each paycheck allows.")
    if s.yearly_return < 0:
        found.append("The schedule is not changed for a falling year, because you cannot know one is "
                     "coming. The comparison shows how it would do if one did.")
    for day, fix in (((s.dates[0], "use the payday after it as pay.next_payday"),
                      (s.following_payday, "set pay.paid_before_new_year = true")) if s.dates else ()):
        if day and may_be_paid_last_year(day):
            found.append(f"The {day} payday may be paid in December because of the holiday or "
                         f"weekend. Ask payroll. If so, it counts toward {day.year - 1}: {fix}.")
    if s.stub:
        short = sum(cash_left(s, pay, 0, 0) < s.stub.minimum - EPS for pay in pays)
        if short:
            found.append(f"{short} of {s.left} paychecks are below your take-home minimum even with no contribution.")
    if s.tiers:
        need = min_percent(s.tiers)
        capped = matched >= match_left - EPS  # the plan pays no more, so no match is lost
        if s.true_up == "every-check":
            short = total_in < sum(eligible) * need / 100 - EPS
        else:
            short = full_match_checks(eligible, contributions, s.tiers, s.true_up) < len(pays)
        short = short and not capped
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
        if capped:
            found.append(f"The match reaches your plan's yearly cap of ${s.match_cap:,.2f}, so nothing is held back "
                         "for the match after that.")
        elif sum(eligible) < sum(pays) - EPS:
            kept = all(c >= pay * min(need, cap) / 100 - EPS for c, pay, cap in zip(contributions, pays, caps))
            found.append("Your pay passes the IRS compensation limit, so the match shown stops there. Plans "
                         "differ on when that happens; " + (
                             "the schedule keeps the minimum going all year." if kept else
                             "ask yours, because this schedule does not keep the minimum going after it."))
    if s.after_tax and sum(after_tax) < s.after_tax - max(pays) / 100:
        found.append(f"Only ${sum(after_tax):,.2f} of the ${s.after_tax:,.2f} in after-tax contributions fits.")
    return found


def build_plan(s, today=None):
    pays = [regular + bonus for regular, bonus in zip(regular_pay(s.salary, s.periods, s.left, s.raises),
                                                      bonus_pay(s.left, s.bonuses))]
    eligible = eligible_pay(pays, wages_so_far(s), s.pay_limit)
    room = max(0.0, s.irs_max - s.contributed_so_far)
    factors = growth_factors(s.left, s.periods, s.yearly_return)
    match_left = inf if s.match_cap is None else max(0.0, s.match_cap - s.matched_so_far)
    roth_caps, pretax_caps = ([most_percent(s, pay, 0, 0, pretax) for pay in pays] for pretax in (0, s.max_percent))
    # Traditional dollars still allowed. They go to the earliest paychecks, and the rest are Roth.
    allowed = inf if s.traditional_max is None else max(0.0, s.traditional_max - s.traditional_so_far)
    need = min_percent(s.tiers)

    def fewest(pay, p):
        """The fewest traditional percents that leave the minimum take-home when a paycheck gives p."""
        return next((t for t in range(p) if cash_left(s, pay, t, p - t) >= s.stub.minimum - EPS), p) if s.stub else 0

    def draft(caps):
        """(caps, the schedules under them, the traditional percents of the recommended one)."""
        while True:
            options = schedules(pays, eligible, room, caps, s.tiers, s.true_up,
                                growth_factors(s.left, s.periods, max(0.0, s.yearly_return)), match_left)
            percents = options["recommended"]
            traditional = kept = [0] * s.left
            if s.type in ("traditional", "best"):
                # What each paycheck needs to earn its match under the minimum is kept for it. Then traditional
                # takes all it can, and best what the minimum needs before it weighs the rest.
                kept = allocate(pays, allowed, [fewest(pay, min(p, need)) for pay, p in zip(pays, percents)], earliest)
                wanted = percents if s.type == "traditional" else [fewest(pay, p) for pay, p in zip(pays, percents)]
                traditional = fill(pays, allowed, in_order(pays, wanted, earliest), kept)
            if s.type == "best":
                traditional = best_split(s.tax, s.traditional_so_far, pays, percents, s.retirement, traditional,
                                         allowed)
            if allowed == inf or not s.stub:
                return caps, options, traditional
            # Roth leaves less take-home, so a paycheck past the limit on traditional dollars can give less. Lower
            # its cap to what it can give with the dollars the paychecks before it leave and those after it keep.
            fits, left = [], allowed - sum(dollars(pays, kept))
            for pay, pre, own, cap in zip(pays, traditional, kept, caps):
                left += pay * own / 100
                fits.append(min(cap, most_percent(s, pay, 0, 0, int((left + EPS) // (pay / 100)))))
                left -= pay * pre / 100
            if fits == caps:
                return caps, options, traditional
            caps = fits

    def score(draft):
        """Match first, then worth in retirement on equal take-home: what is not contributed is invested in an
        ordinary account. The match is taxed in retirement, like traditional."""
        _, options, traditional = draft
        put_in, pre = dollars(pays, options["recommended"]), sum(dollars(pays, traditional))
        paid, later = compute_match(eligible, put_in, s.tiers, s.true_up, match_left)
        match = sum(paid) + later
        return round(match, 2), round(value_at_retirement(
            sum(put_in) + match, pre + match, s.tax.saved(pre, s.traditional_so_far) - sum(put_in), s.retirement), 2)

    # Traditional leaves more take-home, so under a minimum it lets a paycheck give more.
    most = roth_caps if s.type in (None, "roth") else pretax_caps
    widest = chosen = draft(most)
    if s.type == "best" and most != roth_caps:
        # Giving more means more of it has to be traditional. Stopping where Roth does, or where the match
        # does, may be worth more in retirement, but is taken only if it earns as much match.
        chosen = max(widest, draft([max(roth, min(cap, need)) for roth, cap in zip(roth_caps, most)]),
                     draft(roth_caps), key=score)
    caps, options, traditional = chosen

    comparison = []
    for name, percents in options.items():
        put_in = dollars(pays, percents)
        paid, later = compute_match(eligible, put_in, s.tiers, s.true_up, match_left)
        invested = [c + m for c, m in zip(put_in, paid)] if s.rate_known else put_in
        growth = sum(x * (factor - 1) for x, factor in zip(invested, factors))
        comparison.append({
            "schedule": name,
            "contributed": round(sum(put_in), 2),
            "match": round(sum(paid), 2) if s.rate_known else None,
            "true_up_after_year_end": round(later, 2) if s.rate_known else None,
            "full_match_paychecks": full_match_checks(eligible, put_in, s.tiers, s.true_up, match_left)
            if s.tiers else None,
            "growth_by_year_end": round(growth, 2),
            "profit": round(sum(paid) + later + growth, 2) if s.rate_known else None,
        })

    percents = options["recommended"]
    contributions = dollars(pays, percents)
    paid, later = compute_match(eligible, contributions, s.tiers, s.true_up, match_left)

    held_back = sum(dollars(pays, caps)) < room - EPS and pretax_caps != roth_caps
    kinds = compare_kinds(s, sum(contributions), sum(dollars(pays, allocate(pays, allowed, percents, earliest))),
                          sum(dollars(pays, traditional)), held_back,
                          sum(dollars(pays, roth_caps)) >= sum(contributions) - EPS) if s.tax else None

    after_tax = [0] * s.left
    if s.after_tax:
        total_room = s.total_limit - s.contributed_so_far - sum(contributions) - s.matched_so_far - sum(paid) - later
        spare = [most_percent(s, pay, pre, p - pre, 0) for pay, p, pre in zip(pays, percents, traditional)]
        after_tax = allocate(pays, max(0.0, min(s.after_tax, total_room)), spare, earliest)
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
    unused = max(0.0, s.irs_max - running)
    return {
        "irs_max": s.irs_max, "already_contributed": s.contributed_so_far,
        "unused_room": round(unused, 2), "true_up": s.true_up,
        "yearly_return_percent": round(s.yearly_return * 100, 6), "elections": elections, "paychecks": rows,
        "comparison": comparison, "kinds": kinds,
        "retirement_tax_percent": round(s.retirement.tax_rate * 100, 6) if s.retirement else None,
        "after_tax": {"contributed": round(sum(extra), 2), "value_at_retirement": round(
            after_tax_value(sum(extra), s.after_tax_converted_to_roth, s.retirement), 2) if s.retirement else None}
        if s.after_tax else None,
        "warnings": find_warnings(s, pays, eligible, caps, widest[0], contributions, unused, extra, match_left,
                                  sum(paid) + later, today or date.today())}
