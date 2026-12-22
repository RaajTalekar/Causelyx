from calendar_utils import is_leap_year, days_in_month


def test_ordinary_leap_year():
    assert is_leap_year(2024) is True


def test_common_year():
    assert is_leap_year(2023) is False


def test_century_is_not_leap():
    assert is_leap_year(1900) is False


def test_year_2000_is_leap():
    assert is_leap_year(2000) is True


def test_february_2000():
    assert days_in_month(2000, 2) == 29


def test_april():
    assert days_in_month(2023, 4) == 30
