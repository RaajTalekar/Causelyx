from .utils import normalize_title


class Catalog:
    def __init__(self):
        self.books = {}              # isbn -> dict

    def add_book(self, isbn, title, author, copies=1):
        """Register a book; adding the same ISBN again adds copies."""
        if isbn in self.books:
            self.books[isbn]["copies"] += copies
        else:
            self.books[isbn] = {"isbn": isbn, "title": title, "author": author, "copies": copies}

    def find_by_title(self, query):
        """Books whose title contains the query (case-insensitive)."""
        q = normalize_title(query)
        return [b for b in self.books.values() if q in normalize_title(b["title"])]

    def find_by_author(self, query):
        """Books whose author contains the query (case-insensitive)."""
        q = query.lower()
        return [b for b in self.books.values() if q in b["author"].lower()]

    def copies_left(self, isbn):
        """Copies currently on the shelf."""
        return self.books[isbn]["copies"] if isbn in self.books else 0

    def take_copy(self, isbn):
        """Remove one copy from the shelf; False if none is left."""
        if self.copies_left(isbn) <= 0:
            return False
        self.books[isbn]["copies"] -= 1
        return True

    def return_copy(self, isbn):
        """Put one copy back on the shelf."""
        self.books[isbn]["copies"] += 1

    def available_titles(self):
        """Sorted titles that have at least one copy."""
        return sorted(b["title"] for b in self.books.values() if b["copies"] > 0)
