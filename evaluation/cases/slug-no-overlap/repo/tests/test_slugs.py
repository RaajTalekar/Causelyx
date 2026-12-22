from slugs import make_slug, truncate


def test_two_words():
    assert make_slug("Hello World") == "hello-world"


def test_surrounding_spaces():
    assert make_slug("  Trim Me  ") == "trim-me"


def test_single_word():
    assert make_slug("single") == "single"


def test_truncate():
    assert truncate("abcdef", 3) == "abc"
