# 401(k) planner

A command-line tool that tells you what percentage of each remaining paycheck to put in your 401(k) this year to make
the most profit: employer match plus investment growth.

Many plans match each paycheck separately. If you reach the IRS maximum early and your contributions stop, the match
stops too. This tool invests as early as it can while keeping enough room to earn the match on every paycheck. It can
also estimate your take-home pay, keep it above a minimum, and compare traditional, Roth and after-tax contributions.

## Use

Needs Python 3.11 or later. There is nothing else to install.

1. Copy `example.toml` to `my-plan.toml` and put in your own numbers. Git ignores files named `my-*.toml`, so your
   salary stays on your computer.
2. Run it:

```
python -m planner my-plan.toml
```

For `example.toml`, a salary of 85,000, it starts with what to set and when:

```text
Set your contribution to:
  Paychecks 1-7 (2027-01-15 to 2027-04-09): 50% traditional
  Paycheck 8 (2027-04-23): 48% traditional + 2% Roth
  Paychecks 9-14 (2027-05-07 to 2027-07-16): 4% traditional + 46% Roth
  Paycheck 15 (2027-07-30): 25% Roth
  Paychecks 16-26 (2027-08-13 to 2027-12-31): 5% Roth
Room left unused: $0.00
```

Then it lists every paycheck, compares the schedule with two others, and shows when traditional beats Roth:

```text
         Schedule        You     Match  Later true-up  Full-match checks   Growth*   Profit*
      recommended  25,500.00  3,400.00           0.00              26/26  1,290.40  4,690.40
maximum then zero  25,500.00  2,092.31           0.00              16/26  1,300.94  3,393.25
             even  25,500.00  3,400.00           0.00              26/26    961.21  4,361.21
```

```text
Traditional dollars  Tax saved now  Better than Roth if your retirement tax rate is
    first 13,775.00            26%                                     below 22.61%
     next 11,725.00            16%                                     below 13.92%
```

To try a value without editing the file, use `--set`. It can be repeated. `--json` prints JSON.

```
python -m planner my-plan.toml --set pay.salary=90000 --set growth.yearly_return=-20
```

## Settings

Settings in **bold** are required, in an optional section only once you use it. Only `[pay]` and `[plan]` are
required. Percents are plain numbers: `22` means 22%.

### [pay]

| Setting | Meaning |
|---|---|
| **`salary`** | Yearly base salary before tax, without bonuses |
| **`frequency`** | `weekly`, `biweekly`, `semimonthly` or `monthly` |
| **`next_payday`** | The first payday a change can still reach. Changes often take one or two paychecks |
| `paychecks_left` | Use this instead of `next_payday` to count the paychecks yourself |
| `paid_before_new_year` | `true` if payroll pays a January 1 paycheck in December, so it counts toward this year. Used with `next_payday` |
| `contributed_so_far` | What you have contributed this year at all employers, traditional plus Roth |
| `paid_so_far` | Gross pay from this employer this year, from your pay stub. Counts toward `pay_limit`. Without it, your current salary since January is assumed, which is wrong after a bonus, a raise or a mid-year start |
| `bonuses` | A list such as `[{ date = 2027-03-12, amount = 8000 }]`. The date must be a payday |
| `raises` | A list such as `[{ date = 2027-07-01, salary = 105000 }]`. It starts on the next payday |

With `paychecks_left`, write `paycheck = 5` in place of `date`.

### [plan]

Your plan's rules page or Summary Plan Description has `max_percent`, `match` and `true_up`. The IRS announces the
limits each autumn: search irs.gov for the elective deferral limit, the annual compensation limit and the annual
additions limit.

| Setting | Meaning |
|---|---|
| **`irs_max`** | The elective deferral limit, plus the catch-up amount if you are 50 or older (larger at ages 60 to 63, if your plan allows it). Use a lower number if your plan gave you one, as some do for highly paid employees, or if you want to contribute less |
| **`pay_limit`** | The annual compensation limit: the most pay a match may count |
| **`max_percent`** | The most your plan takes from a paycheck, all contribution types together, or the most you can spare |
| **`match`** | Your employer's match, described below |
| `true_up` | Whether the plan repays missed match: `none`, `year-end` or `every-check` |
| `total_limit` | The annual additions limit, on your contributions plus your employer's. It is per employer and leaves out catch-up contributions, so add your catch-up amount and anything you contributed at an earlier employer this year. Needed only for after-tax contributions |
| `match_cap` | The most match your plan pays in a year, in dollars, if it has such a cap. Needs the match in cents |
| `matched_so_far` | Employer match already paid this year. Counts toward `total_limit` and `match_cap` |

For the match, write the cents your employer adds per dollar, then the percent of pay it covers. Join steps with `+`.

- `"100c:3%+50c:2%"`: 100 cents on the dollar for the first 3% of pay, then 50 cents for the next 2%
- `"50c:6%"`: 50 cents on the dollar for the first 6%
- `"5%"`: you only know the minimum for the full match
- `"none"`: no match

### [contributions]

| Setting | Meaning |
|---|---|
| `type` | `roth`, `traditional`, or `best`, which splits them using your `[retirement]` guess |
| `traditional_so_far` | How much of `contributed_so_far` was traditional |
| `traditional_max` | The most traditional dollars you may contribute this year, counting `traditional_so_far`. Anything beyond it is Roth, whatever the `type` |
| `after_tax` | Extra after-tax dollars to contribute this year, beyond the IRS maximum. Assumed to earn no match |
| `after_tax_converted_to_roth` | `true` if your plan converts them to Roth, so the growth is never taxed |

You need `traditional_max` if your catch-up contributions must be Roth. That is so when your wages from this employer
last year, as counted for Social Security tax, were above a threshold the IRS sets each year in the notice that
announces the limits. For 2027 contributions it is $155,000 of 2026 wages
([Notice 2026-66](https://www.irs.gov/pub/irs-drop/n-26-66.pdf)). Set `traditional_max` to the elective deferral limit
without the catch-up amount. The earliest paychecks are then traditional until it is reached. Roth leaves less
take-home, so under a `minimum` the later paychecks may give less. If your wages were above the threshold and your
plan has no Roth option, you cannot make catch-up contributions: leave `traditional_max` out and leave the catch-up
amount out of `irs_max`.

### [growth]

| Setting | Meaning |
|---|---|
| `yearly_return` | Assumed return this year, default 7. Use a negative number to see a falling year |

### [tax]

The tool has no tax tables. It asks for the rates that apply to you, which you look up once a year. Add federal and
state rates together.

| Setting | Meaning |
|---|---|
| **`rate`** | Percent on your top dollars of income |
| `dollars_at_rate` | How many of your dollars are in that bracket, before any traditional contributions |
| `next_rate` | Percent in the bracket below |

To find them:

1. Taxable income is your yearly pay, less deductions taken before tax (not your 401(k)), less the standard deduction.
   On a joint return, use both incomes.
2. Find it in the IRS brackets for the year. The IRS announces them each autumn; search irs.gov for "tax inflation
   adjustments". Your bracket's rate is `rate`, and the one below is `next_rate`.
3. `dollars_at_rate` is your taxable income minus the amount where your bracket starts.
4. Add your state's rate to both. If your state taxes traditional 401(k) contributions, leave it out.

For the 2027 example: 85,000 less 2,600 of premiums less 16,600 is 65,800. Single filers pay 22% above 52,025 and 12%
below it. So 13,775 dollars are at 22%, and a 4% state tax makes the rates 26 and 16.

With only `rate`, every dollar is treated as being in your top bracket. Large traditional contributions then look
better than they are.

### [paycheck]

From one recent regular pay stub, without a bonus. This adds take-home pay to the plan. It needs `[tax]`.

| Setting | Meaning |
|---|---|
| **`take_home`** | What reached your bank account |
| **`contributed_percent`** | The percent you were contributing on that stub |
| `contributed_type` | `roth` or `traditional` |
| `minimum` | Never plan a paycheck that leaves less than this |

### [retirement]

| Setting | Meaning |
|---|---|
| **`tax_rate`** | Your guess at the tax rate, federal plus state, on withdrawals |
| **`years_away`** | Years until you withdraw |
| `yearly_return` | Assumed return until then, default 7 |
| `gains_tax_rate` | Tax on gains in an ordinary account, default 15 |

## How it decides

- **When:** each 1% of each paycheck is valued at what it would be worth at year-end, match and growth included. The
  most valuable ones are filled first. Tax is not part of this, because your tax for the year does not depend on when
  you contribute.
- **Uneven pay:** with a bonus or raise, 1% of one paycheck costs more than 1% of another, and a large one may not
  fit after smaller ones are taken. So the tool also tries each paycheck's next percent first and keeps what earns
  more. A schedule that has you change your percent one more time is kept only if it earns $5 more.
- **A match cap:** once the match reaches `match_cap`, later paychecks earn none, so nothing is held back for them
  and the dollars go in earlier.
- **Which type:** traditional saves tax at today's rate, Roth saves it at your rate in retirement. When the plan
  takes the same dollars either way, the tax that traditional saves is assumed to be invested in an ordinary account.
  When your take-home minimum is the limit, that tax saving lets a paycheck give more, so the two rates are compared
  directly. `best` never gives up match to stay Roth.
- **Pay above `pay_limit`:** if there is room for the match minimum on every paycheck, the schedule keeps it going
  after the limit, in case your plan applies the limit to each paycheck. If room is short, it goes to the paychecks
  that earn the match.

## Limits

- Take-home pay is an estimate. It starts from your pay stub and your two tax rates. Bonuses and raises are taxed at
  your top rate, and Social Security is not stopped at its yearly limit.
- Contributions that reach down past two tax brackets are treated as if they stayed in the second.
- The traditional or Roth answer rests on your guess at a future tax rate. Nobody knows that rate.
- You can only set whole percents, so room smaller than 1% of a paycheck stays unused. The tool does not count on
  payroll cutting a contribution short at the IRS maximum. With uneven pay, the whole percents it picks are close
  to the best possible but not always the best.
- It does not model dividends in the ordinary account, IRAs or HSAs.
- Paydays are not moved for weekends or holidays, except around New Year with `paid_before_new_year`. It warns you when
  that could change the tax year.
- Returns are an assumption. Investing early loses to even contributions in a falling year. Vanguard found that
  investing at once beat spreading the money over three months 68% of the time, a year later (MSCI World, 1976-2022:
  [paper](https://corporate.vanguard.com/content/dam/corp/research/pdf/cost_averaging_invest_now_or_temporarily_hold_your_cash.pdf)).
- It does not know about debt, emergency savings or a job change later in the year.

This is a calculator, not financial or tax advice.

## Tests

With [uv](https://docs.astral.sh/uv/):

```
uv run pytest
```

The schedule tests compare against every possible schedule on small cases.

## License

MIT
