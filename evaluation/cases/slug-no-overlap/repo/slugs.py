def make_slug(title):
    """Convert a title into a URL-friendly identifier."""
    return title.strip().lower().replace(" ", "_")


def truncate(text, limit):
    """Cut text to at most `limit` characters."""
    return text[:limit]
