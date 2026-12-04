"""Synthetic invoices for development. All companies and IDs are invented.

The XML contains only the fields this project reads; it is NOT conformant XRechnung.
The PDF is a blank page with an attachment, not a conformant PDF/A-3 ZUGFeRD file.
"""

import io
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from pypdf import PdfWriter

from .parsing import CII, UBL

SELLERS = [("Beispiel Werkzeuge GmbH", "DE000000001"), ("Muster Logistik AG", "DE000000002"),
           ("Test Elektro KG", "DE000000003")]
ITEMS = ["Schrauben M8", "Frachtkosten", "Wartung", "Kabeltrommel", "Beratung"]


def _facts(rng: random.Random, n: int) -> dict:
    seller, vat_id = rng.choice(SELLERS)
    lines = []
    for i in range(1, rng.randint(1, 4) + 1):
        qty = rng.randint(1, 20)
        price = Decimal(rng.randint(100, 20000)) / 100
        lines.append((i, rng.choice(ITEMS), qty, qty * price))
    net = sum(line[3] for line in lines)
    tax = (net * Decimal("0.19")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    issued = date(2026, 1, 1) + timedelta(days=rng.randint(0, 330))
    return {"number": f"RE-2026-{n:05d}", "issued": issued, "due": issued + timedelta(days=14),
            "seller": seller, "vat_id": vat_id, "buyer": "Demo Käufer GmbH",
            "lines": lines, "net": net, "tax": tax, "gross": net + tax}


def to_ubl(f: dict) -> bytes:
    lines = "".join(
        f"""<cac:InvoiceLine><cbc:ID>{i}</cbc:ID>
<cbc:InvoicedQuantity unitCode="C62">{q}</cbc:InvoicedQuantity>
<cbc:LineExtensionAmount currencyID="EUR">{a:.2f}</cbc:LineExtensionAmount>
<cac:Item><cbc:Name>{name}</cbc:Name></cac:Item></cac:InvoiceLine>"""
        for i, name, q, a in f["lines"])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="{UBL['cac']}" xmlns:cbc="{UBL['cbc']}">
<cbc:ID>{f['number']}</cbc:ID><cbc:IssueDate>{f['issued']}</cbc:IssueDate>
<cbc:DueDate>{f['due']}</cbc:DueDate><cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
<cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
<cac:AccountingSupplierParty><cac:Party>
<cac:PartyTaxScheme><cbc:CompanyID>{f['vat_id']}</cbc:CompanyID>
<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>
<cac:PartyLegalEntity><cbc:RegistrationName>{f['seller']}</cbc:RegistrationName>
</cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
<cac:AccountingCustomerParty><cac:Party><cac:PartyLegalEntity>
<cbc:RegistrationName>{f['buyer']}</cbc:RegistrationName>
</cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>
<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">{f['tax']:.2f}</cbc:TaxAmount>
<cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">{f['net']:.2f}</cbc:TaxableAmount>
<cbc:TaxAmount currencyID="EUR">{f['tax']:.2f}</cbc:TaxAmount>
<cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>19</cbc:Percent></cac:TaxCategory>
</cac:TaxSubtotal></cac:TaxTotal>
<cac:LegalMonetaryTotal>
<cbc:LineExtensionAmount currencyID="EUR">{f['net']:.2f}</cbc:LineExtensionAmount>
<cbc:TaxExclusiveAmount currencyID="EUR">{f['net']:.2f}</cbc:TaxExclusiveAmount>
<cbc:TaxInclusiveAmount currencyID="EUR">{f['gross']:.2f}</cbc:TaxInclusiveAmount>
<cbc:PayableAmount currencyID="EUR">{f['gross']:.2f}</cbc:PayableAmount>
</cac:LegalMonetaryTotal>{lines}</Invoice>""".encode()


def to_cii(f: dict) -> bytes:
    lines = "".join(
        f"""<ram:IncludedSupplyChainTradeLineItem>
<ram:AssociatedDocumentLineDocument><ram:LineID>{i}</ram:LineID>
</ram:AssociatedDocumentLineDocument>
<ram:SpecifiedTradeProduct><ram:Name>{name}</ram:Name></ram:SpecifiedTradeProduct>
<ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">{q}</ram:BilledQuantity>
</ram:SpecifiedLineTradeDelivery><ram:SpecifiedLineTradeSettlement>
<ram:SpecifiedTradeSettlementLineMonetarySummation>
<ram:LineTotalAmount>{a:.2f}</ram:LineTotalAmount>
</ram:SpecifiedTradeSettlementLineMonetarySummation>
</ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>"""
        for i, name, q, a in f["lines"])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="{CII['rsm']}" xmlns:ram="{CII['ram']}"
 xmlns:udt="{CII['udt']}">
<rsm:ExchangedDocument><ram:ID>{f['number']}</ram:ID><ram:TypeCode>380</ram:TypeCode>
<ram:IssueDateTime><udt:DateTimeString format="102">{f['issued']:%Y%m%d}</udt:DateTimeString>
</ram:IssueDateTime></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction>{lines}
<ram:ApplicableHeaderTradeAgreement>
<ram:SellerTradeParty><ram:Name>{f['seller']}</ram:Name>
<ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{f['vat_id']}</ram:ID>
</ram:SpecifiedTaxRegistration></ram:SellerTradeParty>
<ram:BuyerTradeParty><ram:Name>{f['buyer']}</ram:Name></ram:BuyerTradeParty>
</ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
<ram:ApplicableTradeTax><ram:CalculatedAmount>{f['tax']:.2f}</ram:CalculatedAmount>
<ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>{f['net']:.2f}</ram:BasisAmount>
<ram:CategoryCode>S</ram:CategoryCode>
<ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
<ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime>
<udt:DateTimeString format="102">{f['due']:%Y%m%d}</udt:DateTimeString>
</ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>
<ram:SpecifiedTradeSettlementHeaderMonetarySummation>
<ram:LineTotalAmount>{f['net']:.2f}</ram:LineTotalAmount>
<ram:TaxBasisTotalAmount>{f['net']:.2f}</ram:TaxBasisTotalAmount>
<ram:TaxTotalAmount currencyID="EUR">{f['tax']:.2f}</ram:TaxTotalAmount>
<ram:GrandTotalAmount>{f['gross']:.2f}</ram:GrandTotalAmount>
<ram:DuePayableAmount>{f['gross']:.2f}</ram:DuePayableAmount>
</ram:SpecifiedTradeSettlementHeaderMonetarySummation>
</ram:ApplicableHeaderTradeSettlement>
</rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>""".encode()


def to_pdf(xml: bytes | None) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    if xml is not None:
        writer.add_attachment("factur-x.xml", xml)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def generate(out: Path, count: int = 50, seed: int = 42) -> None:
    """Write `count` valid invoices plus three deliberately problematic files."""
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    for n in range(1, count + 1):
        f = _facts(rng, n)
        kind = n % 3
        if kind == 0:
            (out / f"{n:05d}_ubl.xml").write_bytes(to_ubl(f))
        elif kind == 1:
            (out / f"{n:05d}_cii.xml").write_bytes(to_cii(f))
        else:
            (out / f"{n:05d}_zugferd.pdf").write_bytes(to_pdf(to_cii(f)))
    wrong = _facts(rng, count + 1)
    wrong["gross"] += Decimal("100.00")
    (out / "bad_total.xml").write_bytes(to_ubl(wrong))
    (out / "broken.xml").write_bytes(b"<Invoice>")
    (out / "scan_without_xml.pdf").write_bytes(to_pdf(None))
