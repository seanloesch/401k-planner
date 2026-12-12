"""Tax and take-home pay, worked out from your own rates and one pay stub."""
from dataclasses import dataclass
from math import inf

PAYROLL_RATE = 0.0765  # Social Security and Medicare


@dataclass(frozen=True)
class Tax:
    """Your top rate, how many dollars of yearly income it covers, and the rate below it."""
    rate: float
    dollars_at_rate: float = inf
    next_rate: float = 0.0

    def slices(self, traditional, already=0.0):
        """[(dollars, rate)] that traditional contributions save, after `already` contributed this year."""
        first = min(traditional, max(0.0, self.dollars_at_rate - already))
        return [(size, rate) for size, rate in ((first, self.rate), (traditional - first, self.next_rate)) if size > 0]

    def saved(self, traditional, already=0.0):
        return sum(size * rate for size, rate in self.slices(traditional, already))


@dataclass(frozen=True)
class Stub:
    """One recent regular paycheck."""
    take_home: float
    contributed_percent: float
    contributed_type: str = "roth"
    minimum: float = 0.0


def take_home(stub, tax, usual, periods, gross, traditional, taxed):
    """Cash left from a paycheck of `gross`, given a stub for one of `usual`.

    Payroll withholds as if every paycheck were like this one, so savings are worked out on a full year.
    Pay beyond the usual amount, such as a bonus, is taxed at the top rate.
    """
    def saved(dollars):
        return tax.saved(dollars * periods) / periods

    put_in = usual * stub.contributed_percent
    before = stub.take_home + put_in - (saved(put_in) if stub.contributed_type == "traditional" else 0.0)
    from_usual = traditional * min(1.0, usual / gross)
    return (before + (gross - usual) * (1 - tax.rate - PAYROLL_RATE)
            - traditional - taxed + saved(from_usual) + (traditional - from_usual) * tax.rate)
