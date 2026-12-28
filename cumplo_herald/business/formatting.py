"""How the messages show amounts and names."""

from datetime import date

MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip


def format_money(amount: int) -> str:
    """Write Chilean pesos, such as $1.234.567."""
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,}".replace(",", ".")


def format_month(month: date) -> str:
    """Write the name of a month, whatever the language of the server is."""
    return MONTHS[month.month - 1]
