import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import RETIREMENT, TAX, plan
from planner.cli import main
from planner.report import money, render, table

PROJECT = Path(__file__).resolve().parents[1]
EXAMPLE = str(PROJECT / "example.toml")


def run(capsys, *argv):
    try:
        code = main(list(argv))
    except SystemExit as stop:
        code = stop.code
    out, err = capsys.readouterr()
    return code, out, err


# Text

def test_money_and_table():
    assert (money(None), money(1234.5), money(-2)) == ("unknown", "1,234.50", "-2.00")
    assert table(["a", "long"], [["wide", 1]]) == ["   a  long", "wide     1"]


@pytest.mark.parametrize("changes, expected", [
    ({}, ["  Paychecks 1-4: 75%", "  Paycheck 5: 19%", "Gross left is before taxes"]),
    ({"plan.match": "none"}, ["  Paychecks 7-26: 0%", " - "]),
    ({"plan.match": "5%"}, ["unknown", "26/26"]),
    ({**TAX, "contributions.type": "traditional"}, ["75% traditional", "Gross left", "Add a [retirement]"]),
    ({**TAX, **RETIREMENT, "contributions.type": "best", "pay.salary": 75000, "plan.max_percent": 50},
     ["21% traditional + 29% Roth", "Worth in retirement", "That rate is your guess"]),
    ({**TAX, "paycheck.take_home": 4000, "paycheck.contributed_percent": 5}, ["Take-home is estimated from your pay stub"]),
    ({"contributions.after_tax": 5000, "plan.total_limit": 75000}, ["% after-tax", "After-tax contributions: $"]),
    ({"pay.contributed_so_far": 25000}, ["Warnings:", "April 15"]),
    ({"plan.match_cap": 3000}, ["3,000.00", "26/26", "yearly cap of $3,000.00"]),
    ({**TAX, "pay.salary": 104000, "plan.irs_max": 32500, "plan.max_percent": 50, "contributions.type": "traditional",
      "contributions.traditional_max": 24500},
     ["Paycheck 13: 12% traditional + 38% Roth", "Paychecks 14-15: 50% Roth", "most traditional allowed", "24,480.00"])])
def test_text_shows(changes, expected):
    text = render(plan(changes))
    assert text.isascii()
    for words in expected:
        assert words in text


def test_text_and_json_agree(capsys):
    _, text, _ = run(capsys, EXAMPLE)
    _, raw, _ = run(capsys, EXAMPLE, "--json")
    data = json.loads(raw)
    for c in data["comparison"]:
        line = next(x for x in text.splitlines() if re.match(rf"\s*{c['schedule']}\s", x))
        assert all(money(c[key]) in line for key in ("contributed", "match", "growth_by_year_end", "profit"))
    for p in data["paychecks"]:
        line = next(x for x in text.splitlines() if re.match(rf"\s*{p['paycheck']}\s+{p['date']}", x))
        assert all(money(p[key]) in line for key in ("gross", "contribution", "match", "total_for_year", "take_home"))
    for c in data["kinds"]["choices"]:
        assert any(c["choice"] in x and money(c["value_at_retirement"]) in x for x in text.splitlines())


# Command line

def test_set_changes_one_value(capsys):
    _, raw, _ = run(capsys, EXAMPLE, "--json", "--set", "pay.salary=60000", "--set", "pay.frequency=monthly")
    assert json.loads(raw)["paychecks"][0]["gross"] == 5000


@pytest.mark.parametrize("argv", [
    [], ["missing.toml"], [EXAMPLE, "extra"], [EXAMPLE, "--nope"], [EXAMPLE, "--set"], [EXAMPLE, "--set", "pay.salary"],
    [EXAMPLE, "--set", "pay.salary=-1"], [EXAMPLE, "--set", "pay.salry=1"], [EXAMPLE, "--js"],
    [EXAMPLE, "--set", "tax.state=4"],
    [EXAMPLE, "--set", "plan.match=5%", "--set", "contributions.after_tax=5000", "--set", "plan.total_limit=75000"]])
def test_bad_input_is_one_line_and_nonzero(capsys, argv):
    code, out, err = run(capsys, *argv)
    assert code == 2 and out == ""
    assert err.startswith("error: ") and err.count("\n") == 1


def test_runs_as_a_module():
    done = subprocess.run([sys.executable, "-m", "planner", EXAMPLE], cwd=PROJECT, capture_output=True, text=True)
    assert done.returncode == 0 and done.stderr == ""
    assert done.stdout.startswith("IRS maximum $25,500.00")


# Files in the repo

def test_readme_example_is_what_the_tool_prints(capsys):
    readme = (PROJECT / "README.md").read_text(encoding="ascii")
    _, text, _ = run(capsys, EXAMPLE)
    blocks = re.findall(r"```text\n(.*?)```", readme, re.S)
    assert len(blocks) >= 2
    for block in blocks:
        assert block.strip("\n") in text


def test_readme_lists_every_setting():
    from planner.settings import SCHEMA
    readme = (PROJECT / "README.md").read_text(encoding="ascii")
    for section, keys in SCHEMA.items():
        assert f"[{section}]" in readme
        for key in keys:
            assert f"`{key}`" in readme, f"{section}.{key}"


def test_personal_settings_are_ignored_by_git():
    def ignored(name):
        return subprocess.run(["git", "check-ignore", "-q", name], cwd=PROJECT).returncode == 0
    assert ignored("my-plan.toml") and ignored("my-2027.toml") and not ignored("example.toml")
