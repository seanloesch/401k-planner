"""Traditional, Roth and after-tax contributions compared."""
from dataclasses import dataclass
from math import inf

from planner.errors import EPS


@dataclass(frozen=True)
class Retirement:
    """The guess the traditional or Roth question turns on. Rates are fractions."""
    tax_rate: float
    years_away: int
    yearly_return: float = 0.07
    gains_tax_rate: float = 0.15

    @property
    def sheltered(self):
        """What $1 in the 401(k) grows to."""
        return (1 + self.yearly_return) ** self.years_away

    @property
    def taxable(self):
        """What $1 in an ordinary account is worth after tax on the gain."""
        gain = self.sheltered - 1
        return 1 + gain * (1 - self.gains_tax_rate if gain > 0 else 1)


def break_even(rate_now, retirement=None):
    """Traditional wins if the tax rate in retirement is below this.

    With a Retirement, the plan takes the same dollars either way, so the tax that traditional saves has to be
    invested in an ordinary account, where the gain is taxed. Without one the two rates are simply compared.
    That is right when take-home pay is the limit, because the tax saved then goes into the plan.
    """
    return rate_now if retirement is None else rate_now * retirement.taxable / retirement.sheltered


def value_at_retirement(contributed, traditional, tax_saved, retirement):
    """After-tax worth of this year's contributions, with the tax saved now invested on the side."""
    return ((contributed - traditional * retirement.tax_rate) * retirement.sheltered
            + tax_saved * retirement.taxable)


def after_tax_value(dollars, converted, retirement):
    """Worth of after-tax contributions. Converted to Roth, the growth is never taxed."""
    grown = dollars * retirement.sheltered
    return grown if converted else grown - max(0.0, grown - dollars) * retirement.tax_rate


def best_split(tax, already, pays, percents, retirement, least=None, most=inf):
    """How many of each paycheck's percents should be traditional, earliest paychecks first.

    least is how many must be traditional whatever the retirement guess. most is the traditional dollars allowed.
    """
    def gain(dollars):
        return value_at_retirement(0, dollars, tax.saved(dollars, already), retirement)

    split = list(least or [0] * len(pays))
    total = sum(pay * p / 100 for pay, p in zip(pays, split))
    for i, pay in enumerate(pays):
        while (split[i] < percents[i] and total + pay / 100 <= most + EPS
               and gain(total + pay / 100) > gain(total) + EPS):
            split[i], total = split[i] + 1, total + pay / 100
    return split
