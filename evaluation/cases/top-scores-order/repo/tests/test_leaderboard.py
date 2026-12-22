from leaderboard import top_scores, average_score, rank_of


def test_top_two():
    assert top_scores([5, 9, 1, 7], 2) == [9, 7]


def test_top_all():
    assert top_scores([2, 8, 4], 3) == [8, 4, 2]


def test_average():
    assert average_score([2, 4, 6]) == 4


def test_average_empty():
    assert average_score([]) == 0


def test_rank():
    assert rank_of(9, [5, 9, 1, 7]) == 1
