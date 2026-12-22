def paginate(items, page, per_page):
    """Items on a 1-based page number."""
    start = page * per_page
    return items[start:start + per_page]


def total_pages(count, per_page):
    """How many pages are needed for `count` items."""
    return (count + per_page - 1) // per_page
