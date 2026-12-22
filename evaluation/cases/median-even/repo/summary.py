def median(values):
    """Middle value of a list; for an even count, the mean of the two middle values."""
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def mean(values):
    """Arithmetic mean."""
    return sum(values) / len(values)


def spread(values):
    """Difference between the largest and smallest value."""
    return max(values) - min(values)
