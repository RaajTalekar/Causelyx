from stats import largest, smallest


def test_largest():
    assert largest([3, 9, 2]) == 9


def test_largest_empty():
    assert largest([]) is None


def test_smallest():
    assert smallest([3, 9, 2]) == 2


def test_smallest_empty():
    assert smallest([]) is None
