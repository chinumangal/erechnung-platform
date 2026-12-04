"""Deterministic parsers for UBL, CII and PDFs with embedded XML (ZUGFeRD / Factur-X)."""

import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from lxml import etree
from pypdf import PdfReader

from .model import Invoice, Line, TaxSubtotal

MAX_BYTES = 10 * 1024 * 1024
EMBEDDED_NAMES = {"factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml"}

UBL = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
CII = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


class ParseError(Exception):
    pass


class NoStructuredData(ParseError):
    """A PDF without embedded XML: a candidate for the AI extraction stage."""


def _text(node, path, ns):
    found = node.find(path, ns)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _decimal(node, path, ns):
    raw = _text(node, path, ns)
    if raw is None:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ParseError(f"not a number at {path}: {raw!r}") from exc
    if not value.is_finite() or abs(value) >= Decimal("1e12"):
        raise ParseError(f"amount out of range at {path}: {raw!r}")
    return value


def _date(raw: str | None, fmt: str) -> date | None:
    if raw is None:
        return None
    try:
        return datetime.strptime(raw, fmt).date()
    except ValueError as exc:
        raise ParseError(f"invalid date: {raw!r}") from exc


def parse_xml(data: bytes) -> Invoice:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"malformed XML: {exc}") from exc
    if root.getroottree().docinfo.doctype:
        raise ParseError("DTDs are not allowed")
    name = etree.QName(root).localname
    if name in ("Invoice", "CreditNote"):
        return _parse_ubl(root, name)
    if name == "CrossIndustryInvoice":
        return _parse_cii(root)
    raise ParseError(f"unknown root element: {name}")


def _parse_ubl(root, name: str) -> Invoice:
    ns = UBL
    credit = name == "CreditNote"
    line_tag, qty_tag = (
        ("CreditNoteLine", "CreditedQuantity") if credit else ("InvoiceLine", "InvoicedQuantity")
    )
    seller = "cac:AccountingSupplierParty/cac:Party/"
    buyer = "cac:AccountingCustomerParty/cac:Party/"
    totals = "cac:LegalMonetaryTotal/cbc:"
    vat_id = root.xpath(
        "cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme"
        "[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID/text()",
        namespaces=ns,
    )
    currency = _text(root, "cbc:DocumentCurrencyCode", ns)
    # A second TaxTotal may repeat the VAT amount in the accounting currency; skip it.
    tax_totals = [
        t
        for t in root.findall("cac:TaxTotal", ns)
        if t.find("cbc:TaxAmount", ns) is not None
        and t.find("cbc:TaxAmount", ns).get("currencyID") in (currency, None)
    ]
    tax_total = tax_totals[0] if tax_totals else None

    inv = Invoice(
        syntax="UBL",
        number=_text(root, "cbc:ID", ns),
        issue_date=_date(_text(root, "cbc:IssueDate", ns), "%Y-%m-%d"),
        type_code=_text(root, "cbc:CreditNoteTypeCode" if credit else "cbc:InvoiceTypeCode", ns),
        currency=currency,
        due_date=_date(_text(root, "cbc:DueDate", ns), "%Y-%m-%d"),
        seller_name=_text(root, seller + "cac:PartyLegalEntity/cbc:RegistrationName", ns),
        seller_vat_id=vat_id[0].strip() if vat_id else None,
        buyer_name=_text(root, buyer + "cac:PartyLegalEntity/cbc:RegistrationName", ns),
        line_total=_decimal(root, totals + "LineExtensionAmount", ns),
        allowance_total=_decimal(root, totals + "AllowanceTotalAmount", ns),
        charge_total=_decimal(root, totals + "ChargeTotalAmount", ns),
        net_total=_decimal(root, totals + "TaxExclusiveAmount", ns),
        tax_total=None if tax_total is None else _decimal(tax_total, "cbc:TaxAmount", ns),
        gross_total=_decimal(root, totals + "TaxInclusiveAmount", ns),
        prepaid=_decimal(root, totals + "PrepaidAmount", ns),
        rounding=_decimal(root, totals + "PayableRoundingAmount", ns),
        due_amount=_decimal(root, totals + "PayableAmount", ns),
    )
    # Only the XRechnung extension adds third-party payments to the amount due.
    if "extension:xrechnung" in (_text(root, "cbc:CustomizationID", ns) or ""):
        paid = [_decimal(p, "cbc:PaidAmount", ns) for p in root.findall("cac:PrepaidPayment", ns)]
        inv.third_party = sum((a for a in paid if a is not None), Decimal(0))
    for line in root.findall(f"cac:{line_tag}", ns):
        inv.lines.append(
            Line(
                line_id=_text(line, "cbc:ID", ns) or "",
                description=_text(line, "cac:Item/cbc:Name", ns) or "",
                quantity=_decimal(line, f"cbc:{qty_tag}", ns),
                net_amount=_decimal(line, "cbc:LineExtensionAmount", ns),
            )
        )
    if tax_total is not None:
        for sub in tax_total.findall("cac:TaxSubtotal", ns):
            inv.taxes.append(
                TaxSubtotal(
                    category=_text(sub, "cac:TaxCategory/cbc:ID", ns) or "",
                    rate=_decimal(sub, "cac:TaxCategory/cbc:Percent", ns),
                    taxable_amount=_decimal(sub, "cbc:TaxableAmount", ns),
                    tax_amount=_decimal(sub, "cbc:TaxAmount", ns),
                )
            )
    return inv


def _parse_cii(root) -> Invoice:
    ns = CII
    doc = "rsm:ExchangedDocument/"
    tx = "rsm:SupplyChainTradeTransaction/"
    agreement = tx + "ram:ApplicableHeaderTradeAgreement/"
    settle = root.find(tx + "ram:ApplicableHeaderTradeSettlement", ns)
    if settle is None:
        raise ParseError("CII invoice without settlement block")
    totals = "ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:"
    currency = _text(settle, "ram:InvoiceCurrencyCode", ns)
    # BT-111 (accounting currency) uses the same element, so match on currency.
    tax_total = None
    for node in settle.findall(totals + "TaxTotalAmount", ns):
        if node.get("currencyID") in (currency, None):
            tax_total = _decimal(node, ".", ns)
            break

    inv = Invoice(
        syntax="CII",
        number=_text(root, doc + "ram:ID", ns),
        issue_date=_date(_text(root, doc + "ram:IssueDateTime/udt:DateTimeString", ns), "%Y%m%d"),
        type_code=_text(root, doc + "ram:TypeCode", ns),
        currency=currency,
        due_date=_date(
            _text(
                settle,
                "ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString",
                ns,
            ),
            "%Y%m%d",
        ),
        seller_name=_text(root, agreement + "ram:SellerTradeParty/ram:Name", ns),
        seller_vat_id=_text(
            root,
            agreement
            + "ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']",
            ns,
        ),
        buyer_name=_text(root, agreement + "ram:BuyerTradeParty/ram:Name", ns),
        line_total=_decimal(settle, totals + "LineTotalAmount", ns),
        allowance_total=_decimal(settle, totals + "AllowanceTotalAmount", ns),
        charge_total=_decimal(settle, totals + "ChargeTotalAmount", ns),
        net_total=_decimal(settle, totals + "TaxBasisTotalAmount", ns),
        tax_total=tax_total,
        gross_total=_decimal(settle, totals + "GrandTotalAmount", ns),
        prepaid=_decimal(settle, totals + "TotalPrepaidAmount", ns),
        rounding=_decimal(settle, totals + "RoundingAmount", ns),
        due_amount=_decimal(settle, totals + "DuePayableAmount", ns),
    )
    for line in root.findall(tx + "ram:IncludedSupplyChainTradeLineItem", ns):
        inv.lines.append(
            Line(
                line_id=_text(line, "ram:AssociatedDocumentLineDocument/ram:LineID", ns) or "",
                description=_text(line, "ram:SpecifiedTradeProduct/ram:Name", ns) or "",
                quantity=_decimal(
                    line, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", ns
                ),
                net_amount=_decimal(
                    line,
                    "ram:SpecifiedLineTradeSettlement/"
                    "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
                    ns,
                ),
            )
        )
    for tax in settle.findall("ram:ApplicableTradeTax", ns):
        inv.taxes.append(
            TaxSubtotal(
                category=_text(tax, "ram:CategoryCode", ns) or "",
                rate=_decimal(tax, "ram:RateApplicablePercent", ns),
                taxable_amount=_decimal(tax, "ram:BasisAmount", ns),
                tax_amount=_decimal(tax, "ram:CalculatedAmount", ns),
            )
        )
    return inv


def extract_pdf_xml(data: bytes) -> bytes:
    try:
        attachments = PdfReader(io.BytesIO(data)).attachments
        for name, contents in attachments.items():
            if name.lower() in EMBEDDED_NAMES:
                return contents[0]
    except Exception as exc:  # pypdf raises many types on broken input
        raise ParseError(f"unreadable PDF: {exc}") from exc
    raise NoStructuredData("PDF has no embedded invoice XML")


def parse_document(data: bytes) -> Invoice:
    if len(data) > MAX_BYTES:
        raise ParseError("file too large")
    if data.startswith(b"%PDF"):
        data = extract_pdf_xml(data)
        if len(data) > MAX_BYTES:
            raise ParseError("embedded XML too large")
    return parse_xml(data)
