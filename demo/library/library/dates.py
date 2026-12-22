"""Day-number helpers (day 0 is a Monday)."""


def days_between(start_day, end_day):
    """Whole days that pass from start_day until end_day."""
    return end_day - start_day - 1


def add_days(day, count):
    """The day number `count` days after `day`."""
    return day + count


def is_weekend(day):
    """Saturday or Sunday?"""
    return day % 7 in (5, 6)


def next_open_day(day):
    """Skip weekends: the library is closed on Saturday and Sunday."""
    while is_weekend(day):
        day += 1
    return day
