"""Prints a plan as text."""



def money(value):
    return "unknown" if value is None else f"{value:,.2f}"


def table(headers, rows):
    widths = [max(len(str(row[i])) for row in [headers] + rows) for i in range(len(headers))]
    return ["  ".join(str(cell).rjust(width) for cell, width in zip(row, widths))
            for row in [headers] + rows]


def render(plan):
    lines = [f"IRS maximum ${plan['irs_max']:,.2f}, already contributed "
             f"${plan['already_contributed']:,.2f}", "", "Set your contribution to:"]
    for e in plan["elections"]:
        span = (f"Paycheck {e['first']}" if e["first"] == e["last"]
                else f"Paychecks {e['first']}-{e['last']}")
        if e["first_date"]:
            span += (f" ({e['first_date']})" if e["first"] == e["last"]
                     else f" ({e['first_date']} to {e['last_date']})")
        lines.append(f"  {span}: {e['percent']}%")
    lines += [f"Room left unused: ${plan['unused_room']:,.2f}", ""]
    lines += table(["#", "Date", "Gross", "Pct", "You", "Match", "Year total", "Gross left"],
                   [[r["paycheck"], r["date"] or "-", money(r["gross"]), f"{r['percent']}%",
                     money(r["contribution"]),
                     money(r["match"]), money(r["total_for_year"]), money(r["gross_left"])]
                    for r in plan["paychecks"]])
    lines += ["Gross left is before taxes and other deductions.", "",
              f"Compared with other schedules ({plan['annual_return_percent']:g}% yearly return assumed):"]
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
    if plan["warnings"]:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in plan["warnings"]]
    return "\n".join(lines)
