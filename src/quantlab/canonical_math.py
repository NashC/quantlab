"""Shared arithmetic for validated old-share price and new-share ex-date cash.

Callers own the calendar, entitlement, currency and approval checks. Keep the
input number type (Fraction, Decimal or vector) and explicit ledger semantics.
"""


def gross(prior, close, cash=0, split=1):
    return split * (close + cash) / prior


def on_share_basis(basis, close, cash):
    """Preserve the historical floating operation order for frozen matrices."""
    return (close + cash) / basis


def discounted(basis, close, cash):
    return close / (basis - cash)
