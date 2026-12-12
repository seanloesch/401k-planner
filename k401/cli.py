"""Plan 401(k) elections for the most profit: employer match plus investment growth."""
import argparse
import json
import math
import re
import sys
from datetime import date

from k401.errors import InputError
from k401.match import min_percent
from k401.paydays import PERIODS, paydays
from k401.plan import build_plan
from k401.report import render


def number(text):
    try:
        value = float(text.replace(",", "").replace("$", ""))
    except ValueError:
        raise InputError(f"'{text}' is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise InputError(f"'{text}' must be zero or more")
    return value


def percent_return(text):
    try:
        value = float(text.rstrip("%"))
    except ValueError:
        raise InputError(f"--return must be a number, got '{text}'") from None
    if not -100 < value <= 1000:
        raise InputError(f"--return must be above -100 and at most 1000, got {text}")
    return value


def parse_day(text):
    try:
        day = date.fromisoformat(text)
    except ValueError:
        day = None
    if day is None or not 2000 <= day.year <= 2100:
        raise InputError(f"--next-payday must be a real date like 2027-01-15, got '{text}'")
    return day


def whole(text, low, high, name):
    try:
        value = int(text)
    except ValueError:
        raise InputError(f"{name} must be a whole number, got '{text}'") from None
    if not low <= value <= high:
        raise InputError(f"{name} must be {low}-{high}, got {value}")
    return value


def parse_match(text):
    """Return (tiers, rate_known). Each tier is (percent of pay, match rate)."""
    text = text.replace(" ", "").lower()
    if text == "none":
        return [], True
    if re.fullmatch(r"\d+%?", text):
        return [(whole(text.rstrip("%"), 1, 100, "--match percent"), 1.0)], False
    tiers = []
    for part in text.split("+"):
        found = re.fullmatch(r"(\d+(?:\.\d+)?)c:(\d+)%", part)
        if not found:
            raise InputError(f"--match must look like 100c:3%+50c:2%, 5%, or none; got '{text}'")
        cents, width = found.groups()
        tiers.append((whole(width, 1, 100, "--match percent of pay"), float(cents) / 100))
    rates = [rate for _, rate in tiers]
    if min(rates) == 0:
        raise InputError("--match cents must be above zero")
    if rates != sorted(rates, reverse=True):
        raise InputError("--match cents must not rise, for example 100c:3%+50c:2%")
    return tiers, True


def parse_event(text, name):
    position, colon, amount = text.partition(":")
    if not colon:
        raise InputError(f"--{name} must look like 5:20000, got '{text}'")
    return whole(position, 1, 53, f"--{name} paycheck"), number(amount)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"error: {message}\n")


def make_parser():
    p = Parser(prog="k401.py", allow_abbrev=False, description=__doc__,
               epilog="Example: python k401.py --income 150000 --frequency biweekly --next-payday 2027-01-15 "
                      "--irs-max 25500 --max-pct 75 --match 100c:5%")
    p.add_argument("--income", required=True, help="yearly base salary, without bonuses")
    p.add_argument("--frequency", required=True, choices=PERIODS, help="how often you are paid")
    when = p.add_mutually_exclusive_group(required=True)
    when.add_argument("--next-payday", metavar="YYYY-MM-DD",
                      help="first payday a change can still reach (changes often take 1-2 paychecks); "
                           "the rest of that calendar year is worked out from it")
    when.add_argument("--left", help="number of those paydays left this calendar year, if you would "
                                     "rather count them yourself")
    p.add_argument("--irs-max", required=True,
                   help="IRS maximum for your own contributions this year, including any "
                        "catch-up amount you qualify for")
    p.add_argument("--max-pct", required=True,
                   help="plan maximum percent per paycheck, or lower if you need more take-home pay")
    p.add_argument("--match", required=True,
                   help="cents your employer adds per dollar, then the percent of pay it covers: "
                        "100c:3%%+50c:2%% is 100 cents on the dollar for the first 3%% of pay, "
                        "then 50 cents for the next 2%%. Use 5%% if you only know the minimum "
                        "for full match, or none")
    p.add_argument("--ytd", default="0",
                   help="your contributions so far this year at all employers, pre-tax plus Roth, "
                        "including paychecks already locked in (default 0)")
    p.add_argument("--true-up", default="none", choices=["none", "year-end", "every-check"],
                   help="whether the plan repays missed match (default none)")
    p.add_argument("--bonus", action="append", default=[], metavar="N:AMOUNT",
                   help="extra pay in the Nth remaining paycheck; repeatable")
    p.add_argument("--raise", action="append", default=[], dest="raises", metavar="N:SALARY",
                   help="new yearly salary from the Nth remaining paycheck; repeatable")
    p.add_argument("--return", default="7", dest="annual_return",
                   help="assumed yearly return in percent, for the comparison (default 7); "
                        "negative shows a falling year")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    return p


def parse_args(argv):
    a = make_parser().parse_args(argv)
    a.income = number(a.income)
    if a.income == 0:
        raise InputError("--income must be above zero")
    a.dates = a.following_payday = None
    if a.next_payday is not None:
        a.dates, a.following_payday = paydays(parse_day(a.next_payday), a.frequency)
        a.left = len(a.dates)
    else:
        a.left = whole(a.left, 1, PERIODS[a.frequency] + 1, "--left")
    a.max_pct = whole(a.max_pct, 1, 100, "--max-pct")
    a.ytd = number(a.ytd)
    a.irs_max = number(a.irs_max)
    if a.irs_max == 0:
        raise InputError("--irs-max must be above zero")
    a.annual_return = percent_return(a.annual_return)
    a.tiers, a.rate_known = parse_match(a.match)
    if min_percent(a.tiers) > a.max_pct:
        raise InputError(f"the match needs {min_percent(a.tiers)}% but --max-pct is {a.max_pct}%")
    a.bonus = [parse_event(text, "bonus") for text in a.bonus]
    a.raises = [parse_event(text, "raise") for text in a.raises]
    if any(salary == 0 for _, salary in a.raises):
        raise InputError("--raise salary must be above zero")
    return a


def main(argv=None):
    try:
        args = parse_args(argv)
        plan = build_plan(args)
    except InputError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(plan, indent=2) if args.json else render(plan))
    return 0
