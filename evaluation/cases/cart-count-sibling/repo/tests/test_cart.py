from cart import Cart


def make_cart():
    cart = Cart()
    cart.add("apple", 10, 2)
    cart.add("pear", 20)
    return cart


def test_count_counts_quantities():
    assert make_cart().count() == 3


def test_count_after_adding_same_product_twice():
    cart = Cart()
    cart.add("apple", 10)
    cart.add("apple", 10)
    assert cart.count() == 2


def test_count_single_item():
    cart = Cart()
    cart.add("apple", 10)
    assert cart.count() == 1


def test_total():
    assert make_cart().total() == 40


def test_is_empty():
    assert Cart().is_empty() is True
