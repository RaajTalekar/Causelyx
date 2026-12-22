from .utils import format_money, initials


def receipt(member_name, fee):
    """One-line receipt text."""
    return "%s paid %s" % (initials(member_name), format_money(fee))


def overdue_report(rows):
    """rows: list of (title, days_late). Longest delay first."""
    ordered = sorted(rows, key=lambda r: r[1], reverse=True)
    return ["%s - %d days late" % (t, d) for t, d in ordered if d > 0]
