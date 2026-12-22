from shop import compute_total, show_total


def test_total():
    assert compute_total([10, 20]) == 30


def test_show():
    assert show_total(30) == "Total: 30"
