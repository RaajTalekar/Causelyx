def apply_discount(price, percent):
    """Return the price after taking `percent` percent off (percent is 0-100)."""
    return price - price * percent


def add_tax(price, rate=0.18):
    """Price including tax, rounded to paise."""
    return round(price * (1 + rate), 2)


def format_price(amount):
    """Human readable rupee amount."""
    return "Rs. {:.2f}".format(amount)
