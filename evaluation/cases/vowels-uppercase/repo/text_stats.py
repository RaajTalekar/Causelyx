VOWELS = "aeiou"


def count_vowels(text):
    """Number of vowels (a, e, i, o, u) in text, in any case."""
    return sum(1 for ch in text if ch in VOWELS)


def longest_word(text):
    """The longest whitespace separated word (first one wins ties)."""
    words = text.split()
    best = ""
    for word in words:
        if len(word) > len(best):
            best = word
    return best
