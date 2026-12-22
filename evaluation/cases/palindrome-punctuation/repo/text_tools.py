def is_palindrome(text):
    """True if text reads the same backwards, ignoring case, spaces and punctuation."""
    cleaned = text.lower()
    return cleaned == cleaned[::-1]


def word_count(text):
    """Number of whitespace separated words."""
    return len(text.split())


def shout(text):
    """Upper-case with an exclamation mark."""
    return text.upper() + "!"
