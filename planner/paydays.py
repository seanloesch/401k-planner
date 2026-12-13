"""Which days you are paid."""
import calendar
from datetime import date, timedelta

PERIODS = {"weekly": 52, "biweekly": 26, "semimonthly": 24, "monthly": 12}


def paydays(first, frequency):
    """Every payday from `first` through December 31, plus the first one after that."""
    days = [first]
    if frequency in ("weekly", "biweekly"):
        step = timedelta(days=7 if frequency == "weekly" else 14)
        while days[-1].year == first.year:
            days.append(days[-1] + step)
        return days[:-1], days[-1]

    month_end = first.day == calendar.monthrange(first.year, first.month)[1]
    anchor = 31 if month_end else first.day
    if frequency == "monthly":
        anchors = [anchor]
    elif anchor in (15, 31):
        anchors = [15, 31]
    else:
        anchors = sorted([anchor, anchor + 15 if anchor < 15 else anchor - 15])
    found = []
    for year, months in ((first.year, range(first.month, 13)), (first.year + 1, [1])):
        for month in months:
            last = calendar.monthrange(year, month)[1]
            found += [date(year, month, min(day, last)) for day in anchors]
    found = [day for day in found if day >= first]
    return ([day for day in found if day.year == first.year],
            next(day for day in found if day.year > first.year))


def last_weekday(year):
    """The last Monday to Friday of the year."""
    end = date(year, 12, 31)
    return end - timedelta(days=max(0, end.weekday() - 4))


def may_be_paid_last_year(day):
    """True if the last business day before this payday falls in the previous year."""
    if day.month != 1:
        return False
    weekday = day.weekday()  # Monday is 0
    return (day.day == 1 or (day.day == 2 and weekday in (5, 6, 0))
            or (day.day == 3 and weekday == 6))
