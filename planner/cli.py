"""Plan 401(k) elections for the most profit: employer match plus investment growth."""
import argparse
import json
import sys

from planner.errors import InputError
from planner.plan import build_plan
from planner.report import render
from planner.settings import load


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"error: {message}\n")


def make_parser():
    p = Parser(prog="python -m planner", allow_abbrev=False, description=__doc__,
               epilog="Copy example.toml to my-plan.toml, fill it in, then run: python -m planner my-plan.toml")
    p.add_argument("settings", help="your settings file, such as my-plan.toml")
    p.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                   help="try one value without editing the file, such as pay.salary=80000; repeatable")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    return p


def main(argv=None):
    args = make_parser().parse_args(argv)
    try:
        plan = build_plan(load(args.settings, args.set))
    except InputError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(plan, indent=2) if args.json else render(plan))
    return 0
