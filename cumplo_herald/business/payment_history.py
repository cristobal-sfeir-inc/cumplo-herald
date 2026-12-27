"""Summary of how a company has repaid its credits."""

from cumplo_common.models import Portfolio

NO_HISTORY = "New"


def summarize_payment_history(portfolio: Portfolio) -> str:
    """
    Summarize the share of repaid credits that were paid on time, and how many were repaid.

    The percentage is rounded down, so 100% always means every single one.

    """
    paid = portfolio.paid.count
    if not paid:
        return NO_HISTORY
    return f"{100 * portfolio.on_time.count // paid}% ({paid})"
