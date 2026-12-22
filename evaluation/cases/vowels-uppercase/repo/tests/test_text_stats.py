from text_stats import count_vowels, longest_word


def test_lowercase_vowels():
    assert count_vowels("hello") == 2


def test_uppercase_vowels():
    assert count_vowels("HELLO") == 2


def test_no_vowels():
    assert count_vowels("rhythm") == 0


def test_longest_word():
    assert longest_word("a bb ccc") == "ccc"
