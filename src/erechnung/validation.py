"""A SUBSET of EN 16931 business rules, for fast feedback and readable errors.

This is not a conformance check. For that, run the official schematron rules
(for XRechnung: the KoSIT validator) as an additional stage.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .model import Invoice

ZERO = Decimal(0)
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Issue:
    rule: str
    message: str


def validate(inv: Invoice) -> list[Issue]:
    issues: list[Issue] = []

    def fail(rule, message):
        issues.append(Issue(rule, message))

    for rule, value, label in [
        ("BR-02", inv.number, "invoice number"),
        ("BR-03", inv.issue_date, "issue date"),
        ("BR-04", inv.type_code, "invoice type code"),
        ("BR-05", inv.currency, "currency"),
        ("BR-06", inv.seller_name, "seller name"),
        ("BR-07", inv.buyer_name, "buyer name"),
        ("BR-12", inv.line_total, "sum of line net amounts"),
        ("BR-13", inv.net_total, "total without VAT"),
        ("BR-14", inv.gross_total, "total with VAT"),
        ("BR-15", inv.due_amount, "amount due"),
    ]:
        if value is None:
            fail(rule, f"missing {label}")

    if not inv.lines:
        fail("BR-16", "invoice has no lines")

    def check(rule, label, actual, expected):
        if actual is not None and actual != expected:
            fail(rule, f"{label}: stated {actual}, calculated {expected}")

    if inv.lines and all(line.net_amount is not None for line in inv.lines):
        check("BR-CO-10", "sum of lines", inv.line_total,
              sum((line.net_amount for line in inv.lines), ZERO))
    elif inv.lines:
        fail("BR-24", "a line has no net amount")

    if inv.line_total is not None:
        check("BR-CO-13", "total without VAT", inv.net_total,
              inv.line_total - (inv.allowance_total or ZERO) + (inv.charge_total or ZERO))

    if inv.taxes and all(t.tax_amount is not None for t in inv.taxes):
        check("BR-CO-14", "total VAT", inv.tax_total,
              sum((t.tax_amount for t in inv.taxes), ZERO))

    if inv.net_total is not None:
        check("BR-CO-15", "total with VAT", inv.gross_total,
              inv.net_total + (inv.tax_total or ZERO))

    if inv.gross_total is not None:
        check("BR-CO-16", "amount due", inv.due_amount,
              inv.gross_total - (inv.prepaid or ZERO) + (inv.rounding or ZERO)
              + (inv.third_party or ZERO))

    for tax in inv.taxes:
        if None in (tax.rate, tax.taxable_amount, tax.tax_amount):
            continue
        expected = (tax.taxable_amount * tax.rate / 100).quantize(CENT, ROUND_HALF_UP)
        # One cent of tolerance for rounding differences between issuing systems.
        if abs(tax.tax_amount - expected) > CENT:
            fail("BR-CO-17", f"VAT at {tax.rate}%: stated {tax.tax_amount}, calculated {expected}")

    return issues
