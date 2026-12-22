from pagination import paginate, total_pages


def test_first_page():
    assert paginate(list(range(1, 11)), 1, 3) == [1, 2, 3]


def test_second_page():
    assert paginate(list(range(1, 11)), 2, 3) == [4, 5, 6]


def test_total_pages_rounds_up():
    assert total_pages(10, 3) == 4


def test_total_pages_exact():
    assert total_pages(9, 3) == 3
