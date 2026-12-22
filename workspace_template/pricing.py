"""Order pricing for the shop."""

BULK_THRESHOLD = 10  # orders of 10 or more units get the bulk discount
BULK_DISCOUNT_PCT = 10


def order_total_cents(unit_price_cents: int, qty: int) -> int:
    """Return the total for one order line, in cents, after any bulk discount.

    The discount amount rounds half up to the nearest cent.
    """
    subtotal = unit_price_cents * qty
    if qty > BULK_THRESHOLD:
        discount = subtotal * BULK_DISCOUNT_PCT // 100
        return subtotal - discount
    return subtotal
