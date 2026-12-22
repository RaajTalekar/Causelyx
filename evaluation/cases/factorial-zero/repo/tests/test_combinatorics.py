from combinatorics import factorial, choose


def test_factorial_five():
    assert factorial(5) == 120


def test_factorial_zero():
    assert factorial(0) == 1


def test_factorial_one():
    assert factorial(1) == 1


def test_choose():
    assert choose(5, 2) == 10


def test_choose_all():
    assert choose(4, 4) == 1
