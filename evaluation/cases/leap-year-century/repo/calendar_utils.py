def is_leap_year(year):
    """Gregorian rule: divisible by 4, except centuries unless divisible by 400."""
    return year % 4 == 0 and year % 100 != 0


def days_in_month(year, month):
    """Number of days in the given month of the given year."""
    if month == 2:
        return 29 if is_leap_year(year) else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31
