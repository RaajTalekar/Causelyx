def factorial(n):
    """n! for n >= 0 (0! is 1)."""
    if n < 0:
        raise ValueError("n must be non-negative")
    if n == 0:
        return 0
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result


def choose(n, k):
    """Binomial coefficient: number of ways to pick k items out of n."""
    return factorial(n) // (factorial(k) * factorial(n - k))
