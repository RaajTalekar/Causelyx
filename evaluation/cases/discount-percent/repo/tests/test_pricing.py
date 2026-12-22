from pricing import apply_discount, add_tax, format_price


def test_twenty_percent_off():
    assert apply_discount(200, 20) == 160


def test_half_price():
    assert apply_discount(50, 50) == 25


def test_zero_discount():
    assert apply_discount(100, 0) == 100


def test_tax():
    assert add_tax(100) == 118.0


def test_format():
    assert format_price(5) == "Rs. 5.00"
