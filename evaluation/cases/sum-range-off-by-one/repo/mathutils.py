def sum_range(start, end):
    """Sum of all integers from start to end, both included."""
    total = 0
    for n in range(start, end):
        total += n
    return total


def average(numbers):
    """Arithmetic mean of a non-empty list."""
    return sum(numbers) / len(numbers)


def clamp(value, low, high):
    """Limit value to the closed interval [low, high]."""
    return max(low, min(value, high))
