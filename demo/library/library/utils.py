def normalize_title(title):
    """Lower-case a title and collapse repeated spaces."""
    return " ".join(title.lower().split())


def clamp(value, low, high):
    """Keep value inside [low, high]."""
    return max(low, min(value, high))


def format_money(amount):
    """Rupee amount for receipts."""
    return "Rs. %d" % amount


def initials(name):
    """Initials of a person's name."""
    return "".join(part[0].upper() for part in name.split())
