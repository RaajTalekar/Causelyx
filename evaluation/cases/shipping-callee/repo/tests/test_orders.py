from orders import order_total, item_count

LIGHT = [{"price": 100, "qty": 1, "weight": 2}]
HEAVY = [{"price": 100, "qty": 2, "weight": 4}]


def test_light_order():
    assert order_total(LIGHT, "IN") == 140


def test_heavy_order():
    # 200 items + 40 base + 10 * (8 - 5)
    assert order_total(HEAVY, "IN") == 270


def test_unknown_country_uses_default_rate():
    assert order_total(LIGHT, "FR") == 300


def test_item_count():
    assert item_count(HEAVY) == 2
