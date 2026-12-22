from text_tools import is_palindrome, word_count, shout


def test_simple_palindrome():
    assert is_palindrome("racecar") is True


def test_not_a_palindrome():
    assert is_palindrome("hello") is False


def test_panama():
    assert is_palindrome("A man, a plan, a canal: Panama") is True


def test_question_mark():
    assert is_palindrome("Was it a car or a cat I saw?") is True


def test_word_count():
    assert word_count("one two three") == 3


def test_shout():
    assert shout("hi") == "HI!"
