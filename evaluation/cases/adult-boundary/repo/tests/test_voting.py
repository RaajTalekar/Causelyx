from voting import can_vote, voting_message


def test_eighteen_registered():
    assert can_vote(18, True) is True


def test_message_for_eighteen():
    assert voting_message(18, True) == "You may vote."


def test_minor_cannot_vote():
    assert can_vote(17, True) is False


def test_unregistered_cannot_vote():
    assert can_vote(30, False) is False


def test_older_registered():
    assert can_vote(45, True) is True
