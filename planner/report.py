"""Prints a plan as text."""


def money(value):
    return "unknown" if value is None else f"{value:,.2f}"


def table(headers, rows):
    widths = [max(len(str(row[i])) for row in [headers] + rows) for i in range(len(headers))]
    return ["  ".join(str(cell).rjust(width) for cell, width in zip(row, widths))
            for row in [headers] + rows]


def election(e):
    """One line: which paychecks, and what to set."""
    alone = e["first"] == e["last"]
    span = f"Paycheck {e['first']}" if alone else f"Paychecks {e['first']}-{e['last']}"
    if e["first_date"]:
        span += f" ({e['first_date']})" if alone else f" ({e['first_date']} to {e['last_date']})"
    if e["roth_percent"] is None:
        parts = [f"{e['percent']}%"]
    else:
        parts = [f"{e[key]}% {name}" for key, name in (("traditional_percent", "traditional"), ("roth_percent", "Roth"))
                 if e[key]] or ["0%"]
    if e["after_tax_percent"]:
        parts.append(f"{e['after_tax_percent']}% after-tax")
    return f"  {span}: {' + '.join(parts)}"


def render_kinds(plan):
    kinds, known = plan["kinds"], plan["retirement_tax_percent"] is not None
    lines = ["", "Traditional or Roth:"]
    lines += table(["Traditional dollars", "Tax saved now", "Better than Roth if your retirement tax rate is"],
                   [[("first " if i == 0 else "next ") + money(part["dollars"]), f"{part['saves_percent']:g}%",
                     f"below {part['break_even_percent']:g}%"] for i, part in enumerate(kinds["slices"])])
    lines += [""] + table(
        ["Choice", "Traditional", "Tax saved this year"] + ["Worth in retirement*"] * known,
        [[c["choice"], money(c["traditional"]), money(c["tax_saved_this_year"])]
         + [money(c["value_at_retirement"])] * known for c in kinds["choices"]])
    if known:
        lines.append(f"* After tax, if your rate then is {plan['retirement_tax_percent']:g}% and you invest the tax "
                     "you save now. That rate is your guess.")
    else:
        lines.append("Add a [retirement] section with your guess at that rate to compare what each is worth.")
    return lines


def render(plan):
    stub = plan["paychecks"][0]["take_home"] is not None
    lines = [f"IRS maximum ${plan['irs_max']:,.2f}, already contributed "
             f"${plan['already_contributed']:,.2f}", "", "Set your contribution to:"]
    lines += [election(e) for e in plan["elections"]]
    lines += [f"Room left unused: ${plan['unused_room']:,.2f}", ""]
    extra = plan["after_tax"] is not None
    lines += table(
        ["#", "Date", "Gross", "Pct", "You"] + ["After-tax"] * extra
        + ["Match", "Year total", "Take-home" if stub else "Gross left"],
        [[r["paycheck"], r["date"] or "-", money(r["gross"]), f"{r['percent']}%", money(r["contribution"])]
         + [money(r["after_tax_contribution"])] * extra
         + [money(r["match"]), money(r["total_for_year"]), money(r["take_home"] if stub else r["gross_left"])]
         for r in plan["paychecks"]])
    lines += ["Take-home is estimated from your pay stub and tax rates." if stub
              else "Gross left is before taxes and other deductions.", "",
              f"Compared with other schedules ({plan['yearly_return_percent']:g}% yearly return assumed):"]
    count = len(plan["paychecks"])
    lines += table(["Schedule", "You", "Match", "Later true-up", "Full-match checks", "Growth*",
                    "Profit*"],
                   [[c["schedule"], money(c["contributed"]), money(c["match"]),
                     money(c["true_up_after_year_end"]),
                     "-" if c["full_match_paychecks"] is None
                     else f"{c['full_match_paychecks']}/{count}",
                     money(c["growth_by_year_end"]), money(c["profit"])] for c in plan["comparison"]])
    lines.append("* Estimated at the last paycheck of the year. Growth covers your contributions and "
                 "the match, if its rate is known. Profit is match plus growth.")
    if plan["kinds"]:
        lines += render_kinds(plan)
    if extra:
        lines += ["", f"After-tax contributions: ${plan['after_tax']['contributed']:,.2f}"
                  + (f", worth ${plan['after_tax']['value_at_retirement']:,.2f} after tax in retirement"
                     if plan["after_tax"]["value_at_retirement"] is not None else "")]
    if plan["warnings"]:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in plan["warnings"]]
    return "\n".join(lines)
