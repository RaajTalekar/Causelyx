from shipping import shipping_cost


def order_total(items, country):
    """Total payable: item prices plus delivery."""
    subtotal = sum(item["price"] * item["qty"] for item in items)
    weight = sum(item["weight"] * item["qty"] for item in items)
    return subtotal + shipping_cost(weight, country)


def item_count(items):
    """Total number of units in the order."""
    return sum(item["qty"] for item in items)
