RATES = {"IN": 40, "US": 120}


def shipping_cost(weight, country):
    """Base rate by destination plus a surcharge for loads above 5 kg."""
    base = RATES.get(country, 200)
    if weight > 5:
        return base + 10 * weight
    return base
