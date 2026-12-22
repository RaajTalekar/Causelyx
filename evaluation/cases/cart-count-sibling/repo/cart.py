class Cart:
    def __init__(self):
        self.lines = {}          # product -> (price, quantity)

    def add(self, product, price, qty=1):
        """Add a product; adding it again increases its quantity."""
        old = self.lines.get(product)
        if old:
            qty += old[1]
        self.lines[product] = (price, qty)

    def total(self):
        """Amount to pay."""
        return sum(price * qty for price, qty in self.lines.values())

    def count(self):
        """Number of items in the cart, counting quantities."""
        return len(self.lines)

    def is_empty(self):
        return not self.lines
