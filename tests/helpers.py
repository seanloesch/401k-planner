"""Settings for tests. Every number is made up."""
import copy
from datetime import date

from planner.plan import build_plan
from planner.settings import build

BASE = {
    "pay": {"salary": 150000, "frequency": "biweekly", "paychecks_left": 26},
    "plan": {"irs_max": 24500, "max_percent": 75, "match": "100c:5%", "pay_limit": 375000},
}
TAX = {"tax.rate": 22, "tax.dollars_at_rate": 6375, "tax.next_rate": 12}
RETIREMENT = {"retirement.tax_rate": 15, "retirement.years_away": 30}
TODAY = date(2026, 12, 1)


def data(changes=None, **pay):
    """BASE with dotted changes, such as {"plan.match": "none"}. None removes a key."""
    found = copy.deepcopy(BASE)
    found["pay"].update(pay)
    for name, value in (changes or {}).items():
        target = found
        *sections, key = name.split(".")
        for section in sections:
            target = target.setdefault(section, {})
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return found


def settings(changes=None, **pay):
    return build(data(changes, **pay))


def plan(changes=None, **pay):
    return build_plan(settings(changes, **pay), TODAY)


def runs(result, key="percent"):
    """[(percent, how many paychecks)] in order, merging neighbors that only differ in type."""
    found = []
    for paycheck in result["paychecks"]:
        if found and found[-1][0] == paycheck[key]:
            found[-1][1] += 1
        else:
            found.append([paycheck[key], 1])
    return [tuple(run) for run in found]


def row(result, name="recommended"):
    return next(c for c in result["comparison"] if c["schedule"] == name)
