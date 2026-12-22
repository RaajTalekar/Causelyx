from .dates import days_between

DAILY_RATE = 5
MAX_FINE = 200


def overdue_days(due_day, returned_day):
    """How many days late a book came back (0 if on time)."""
    if returned_day <= due_day:
        return 0
    return days_between(due_day, returned_day)


def late_fee(due_day, returned_day):
    """Fee for a late return: DAILY_RATE per overdue day, capped at MAX_FINE."""
    return min(overdue_days(due_day, returned_day) * DAILY_RATE, MAX_FINE)


def waive_fee(fee, percent):
    """Reduce a fee by a waiver percentage (0-100)."""
    return fee - fee * percent // 100


def total_fines(fees):
    """Sum of a member's outstanding fees."""
    return sum(fees)


def has_unpaid_fines(fees, limit=50):
    """Members owing more than `limit` may not borrow."""
    return total_fines(fees) > limit
