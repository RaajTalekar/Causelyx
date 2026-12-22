from .dates import add_days, next_open_day
from .fines import late_fee

LOAN_DAYS = 14


def due_day(borrowed_day):
    """Loans last LOAN_DAYS days and fall due on the next open day."""
    return next_open_day(add_days(borrowed_day, LOAN_DAYS))


def checkout(catalog, member, isbn, today):
    """Lend a book. Returns the due day or None when not possible."""
    if not member.can_borrow() or not catalog.take_copy(isbn):
        return None
    member.add_loan(isbn)
    return due_day(today)


def checkin(catalog, member, isbn, due, today):
    """Take a book back and charge any late fee. Returns the fee."""
    member.remove_loan(isbn)
    catalog.return_copy(isbn)
    fee = late_fee(due, today)
    member.add_fee(fee)
    return fee
