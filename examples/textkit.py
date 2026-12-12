"""textkit: a tiny example library for Living Docs.

This is sample code for the examples/ docs page, not part of the
Living Docs tool itself.
"""


def greet(name):
    """Return a greeting for ``name``."""
    return f"Hello, {name}!"


def slugify(title):
    """Turn a title into a URL slug."""
    return "-".join(title.lower().split())


def total_price(amount):
    """Format a price amount with two decimal places."""
    return f"{amount:.2f}"


def shout(word):
    """Return ``word`` in upper case."""
    return word.upper()
