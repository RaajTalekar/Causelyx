from mathutils import sum_range, average, clamp


def test_sum_range_one_to_five():
    assert sum_range(1, 5) == 15


def test_sum_range_single_value():
    assert sum_range(3, 3) == 3


def test_average():
    assert average([2, 4, 6]) == 4


def test_clamp_high():
    assert clamp(15, 0, 10) == 10


def test_clamp_inside():
    assert clamp(4, 0, 10) == 4
