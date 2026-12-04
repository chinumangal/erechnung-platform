"""Format-independent invoice model. BT-numbers refer to EN 16931 business terms."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Line:
    line_id: str
    description: str
    quantity: Decimal | None
    net_amount: Decimal | None  # BT-131


@dataclass(frozen=True)
class TaxSubtotal:
    category: str  # BT-118
    rate: Decimal | None  # BT-119
    taxable_amount: Decimal | None  # BT-116
    tax_amount: Decimal | None  # BT-117


@dataclass
class Invoice:
    syntax: str  # "UBL" or "CII"
    number: str | None = None  # BT-1
    issue_date: date | None = None  # BT-2
    type_code: str | None = None  # BT-3
    currency: str | None = None  # BT-5
    due_date: date | None = None  # BT-9
    seller_name: str | None = None  # BT-27
    seller_vat_id: str | None = None  # BT-31
    buyer_name: str | None = None  # BT-44
    line_total: Decimal | None = None  # BT-106
    allowance_total: Decimal | None = None  # BT-107
    charge_total: Decimal | None = None  # BT-108
    net_total: Decimal | None = None  # BT-109
    tax_total: Decimal | None = None  # BT-110
    gross_total: Decimal | None = None  # BT-112
    prepaid: Decimal | None = None  # BT-113
    rounding: Decimal | None = None  # BT-114
    due_amount: Decimal | None = None  # BT-115
    third_party: Decimal | None = None  # XRechnung extension, BG-DEX-09
    lines: list[Line] = field(default_factory=list)
    taxes: list[TaxSubtotal] = field(default_factory=list)
