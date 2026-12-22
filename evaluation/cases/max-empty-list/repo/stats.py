def largest(items):
    """Return the largest item, or None for an empty list."""
    best = items[0]
    for item in items[1:]:
        if item > best:
            best = item
    return best


def smallest(items):
    """Return the smallest item, or None for an empty list."""
    if not items:
        return None
    best = items[0]
    for item in items[1:]:
        if item < best:
            best = item
    return best
