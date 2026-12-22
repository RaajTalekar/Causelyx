from library.catalog import Catalog
from library.dates import add_days, is_weekend, next_open_day
from library.fines import late_fee, overdue_days, total_fines, waive_fee
from library.loans import checkin, checkout, due_day
from library.members import Member
from library.reports import overdue_report, receipt
from library.utils import clamp, initials, normalize_title


def make_catalog():
    c = Catalog()
    c.add_book("1", "Clean Code", "Robert Martin", 2)
    c.add_book("2", "The Pragmatic Programmer", "Andrew Hunt")
    return c


def test_late_fee_on_time_is_zero():
    assert late_fee(10, 10) == 0


def test_late_fee_three_days_late():
    assert late_fee(10, 13) == 15


def test_late_fee_is_capped():
    assert late_fee(0, 100) == 200


def test_overdue_days_counts_every_late_day():
    assert overdue_days(10, 12) == 2


def test_waive_half():
    assert waive_fee(40, 50) == 20


def test_total_fines():
    assert total_fines([5, 10]) == 15


def test_add_days():
    assert add_days(3, 14) == 17


def test_weekend_detection():
    assert is_weekend(5) and is_weekend(6) and not is_weekend(4)


def test_next_open_day_skips_weekend():
    assert next_open_day(5) == 7


def test_due_day_after_two_weeks():
    assert due_day(0) == 14


def test_find_by_title_is_case_insensitive():
    assert [b["isbn"] for b in make_catalog().find_by_title("CLEAN")] == ["1"]


def test_find_by_author():
    assert [b["isbn"] for b in make_catalog().find_by_author("hunt")] == ["2"]


def test_adding_same_isbn_adds_copies():
    c = make_catalog()
    c.add_book("1", "Clean Code", "Robert Martin", 1)
    assert c.copies_left("1") == 3


def test_available_titles_sorted():
    assert make_catalog().available_titles() == ["Clean Code", "The Pragmatic Programmer"]


def test_checkout_reduces_copies():
    c, m = make_catalog(), Member("Asha Rao")
    assert checkout(c, m, "2", 0) == 14
    assert c.copies_left("2") == 0


def test_cannot_checkout_when_no_copy():
    c, m = make_catalog(), Member("Asha Rao")
    checkout(c, m, "2", 0)
    assert checkout(c, Member("Ben"), "2", 0) is None


def test_loan_limit():
    c, m = Catalog(), Member("Asha Rao")
    for i in range(4):
        c.add_book(str(i), "T%d" % i, "A", 1)
    results = [checkout(c, m, str(i), 0) for i in range(4)]
    assert results[3] is None


def test_unpaid_fines_block_borrowing():
    m = Member("Asha Rao")
    m.add_fee(60)
    assert m.can_borrow() is False


def test_pay_all():
    m = Member("Asha Rao")
    m.add_fee(10)
    m.add_fee(5)
    assert m.pay_all() == 15


def test_checkin_charges_late_fee():
    c, m = make_catalog(), Member("Asha Rao")
    checkout(c, m, "1", 0)
    assert checkin(c, m, "1", 14, 17) == 15


def test_utils():
    assert normalize_title("  Clean   CODE ") == "clean code"
    assert clamp(9, 0, 5) == 5
    assert initials("asha rao") == "AR"


def test_receipt_and_report():
    assert receipt("Asha Rao", 15) == "AR paid Rs. 15"
    assert overdue_report([("A", 2), ("B", 5), ("C", 0)]) == ["B - 5 days late", "A - 2 days late"]
