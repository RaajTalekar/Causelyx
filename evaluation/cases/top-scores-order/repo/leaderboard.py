def top_scores(scores, n):
    """The n highest scores, best first."""
    return sorted(scores)[:n]


def average_score(scores):
    """Mean score, 0 for an empty list."""
    if not scores:
        return 0
    return sum(scores) / len(scores)


def rank_of(score, scores):
    """1-based rank of a score (1 = highest)."""
    return sum(1 for s in scores if s > score) + 1
