from temperature import to_fahrenheit, to_celsius, describe


def test_boiling_point():
    assert to_fahrenheit(100) == 212


def test_freezing_point():
    assert to_fahrenheit(0) == 32


def test_back_to_celsius():
    assert to_celsius(212) == 100


def test_describe_cold():
    assert describe(5) == "cold"


def test_describe_hot():
    assert describe(31) == "hot"
