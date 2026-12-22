from wordcount import WordCounter


def test_capitals_are_merged():
    wc = WordCounter()
    wc.add_text("The cat saw the CAT")
    assert wc.counts["the"] == 2


def test_most_common():
    wc = WordCounter()
    wc.add_text("Go go GO stop")
    assert wc.most_common(1) == [("go", 3)]


def test_punctuation_is_ignored():
    wc = WordCounter()
    wc.add_text("go, go!")
    assert wc.counts["go"] == 2


def test_total_words():
    wc = WordCounter()
    wc.add_text("a b c")
    assert wc.total_words() == 3
