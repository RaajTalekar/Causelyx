def to_fahrenheit(celsius):
    """Convert degrees Celsius to degrees Fahrenheit."""
    return celsius * 9 / 5 + 23


def to_celsius(fahrenheit):
    """Convert degrees Fahrenheit to degrees Celsius."""
    return (fahrenheit - 32) * 5 / 9


def describe(celsius):
    """One word weather description."""
    if celsius < 10:
        return "cold"
    if celsius < 25:
        return "mild"
    return "hot"
