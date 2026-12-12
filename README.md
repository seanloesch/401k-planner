# 401(k) planner

A command-line tool that tells you what percentage of each remaining paycheck to put in your 401(k) this year to make
the most profit: employer match plus investment growth.

Many plans match each paycheck separately. If you reach the IRS maximum early and your contributions stop, the match
stops too. This tool invests as early as it can while keeping enough room to earn the match on every paycheck.

## Use

Needs Python 3 (tested on 3.14). There is nothing else to install.

```
python k401.py --income 100000 --frequency biweekly --next-payday 2027-01-15 --irs-max 25500 --max-pct 50 --match 100c:3%+50c:2%
```

```
Set your contribution to:
  Paychecks 1-11 (2027-01-15 to 2027-06-04): 50%
  Paycheck 12 (2027-06-18): 43%
  Paychecks 13-26 (2027-07-02 to 2027-12-31): 5%
```

It also prints every paycheck and compares the result with two other schedules. For this example, at a 7% yearly return:

| Schedule | Match | Growth | Profit |
|---|---|---|---|
| Recommended | $4,000 | $1,371 | $5,371 |
| Maximum, then zero | $2,154 | $1,391 | $3,544 |
| Even all year | $4,000 | $990 | $4,990 |

## What to enter

| Option | Meaning |
|---|---|
| `--income` | Yearly base salary, without bonuses |
| `--frequency` | `weekly`, `biweekly`, `semimonthly` or `monthly` |
| `--next-payday` | First payday a change can still reach. Or give a count with `--left` |
| `--irs-max` | IRS maximum for your own contributions this year, including any catch-up amount |
| `--max-pct` | The most your plan lets you contribute per paycheck, in percent |
| `--match` | Your employer's match, described below |
| `--ytd` | What you have already contributed this year, at all employers |
| `--bonus 5:20000` | Adds 20,000 to the 5th remaining paycheck |
| `--raise 14:110000` | Changes your salary from the 14th remaining paycheck |
| `--true-up` | Whether your plan repays missed match: `none`, `year-end` or `every-check` |
| `--return` | Assumed yearly return, default 7. Use a negative number to see a falling year |
| `--json` | Prints JSON |

Your plan's rules page or Summary Plan Description has the maximum percent, the match and any true-up.

### Match

Write the cents your employer adds per dollar, then the percent of pay it covers. Join steps with `+`.

- `100c:3%+50c:2%`: 100 cents on the dollar for the first 3% of pay, then 50 cents for the next 2%
- `50c:6%`: 50 cents on the dollar for the first 6%
- `5%`: you only know the minimum for the full match
- `none`: no match

## Limits

- It does not work out taxes or take-home pay. Lower `--max-pct` if you need more of each paycheck.
- It does not model a yearly dollar cap on the match.
- Paydays are not moved for weekends or holidays. It warns you when that could change the tax year.
- Returns are an assumption. Investing early loses to even contributions in a falling year.
- It does not know about debt, emergency savings or a job change later in the year.

This is a calculator, not financial advice.

## Tests

```
python -m pip install pytest
python -m pytest
```

## License

MIT
