import random
from decimal import Decimal

import pytest

from erechnung.parsing import NoStructuredData, ParseError, parse_document
from erechnung.storage import connect, ingest_file
from erechnung.synthetic import _facts, generate, to_cii, to_pdf, to_ubl
from erechnung.validation import validate


@pytest.fixture
def facts():
    return _facts(random.Random(1), 1)


@pytest.mark.parametrize("render", [to_ubl, to_cii, lambda f: to_pdf(to_cii(f))])
def test_all_formats_give_the_same_values(facts, render):
    inv = parse_document(render(facts))
    assert inv.number == facts["number"]
    assert inv.issue_date == facts["issued"]
    assert inv.due_date == facts["due"]
    assert inv.seller_vat_id == facts["vat_id"]
    assert inv.gross_total == facts["gross"]
    assert inv.tax_total == facts["tax"]
    assert len(inv.lines) == len(facts["lines"])
    assert validate(inv) == []


@pytest.mark.parametrize("render", [to_ubl, to_cii])
def test_wrong_total_is_reported(facts, render):
    facts["gross"] += Decimal("1.00")
    assert "BR-CO-15" in {i.rule for i in validate(parse_document(render(facts)))}


def test_extension_third_party_payment_counts_towards_amount_due(facts):
    due = facts["gross"] + Decimal("10.00")
    xml = to_ubl(facts).decode()
    xml = xml.replace(
        "<cbc:ID>", "<cbc:CustomizationID>x:extension:xrechnung</cbc:CustomizationID><cbc:ID>", 1
    )
    xml = xml.replace(
        "<cac:TaxTotal>",
        "<cac:PrepaidPayment><cbc:PaidAmount>10.00</cbc:PaidAmount></cac:PrepaidPayment>"
        "<cac:TaxTotal>",
    )
    xml = xml.replace(
        f'<cbc:PayableAmount currencyID="EUR">{facts["gross"]:.2f}',
        f'<cbc:PayableAmount currencyID="EUR">{due:.2f}',
    )
    assert validate(parse_document(xml.encode())) == []


def test_dtd_is_rejected():
    with pytest.raises(ParseError):
        parse_document(b'<!DOCTYPE Invoice [<!ENTITY a "b">]><Invoice>&a;</Invoice>')


def test_pdf_without_xml_is_routed_to_ai():
    with pytest.raises(NoStructuredData):
        parse_document(to_pdf(None))


def test_ingest_is_idempotent_and_detects_duplicates(tmp_path, facts):
    con = connect(":memory:")
    first, second = tmp_path / "a.xml", tmp_path / "b.xml"
    first.write_bytes(to_ubl(facts))
    second.write_bytes(to_cii(facts))
    assert ingest_file(con, first) == "accepted"
    assert ingest_file(con, first) == "skipped"
    assert ingest_file(con, second) == "duplicate"
    assert con.execute("SELECT count(*) FROM invoices").fetchone()[0] == 1


def test_generated_batch(tmp_path):
    generate(tmp_path, count=9)
    con = connect(":memory:")
    outcomes = sorted(ingest_file(con, p) for p in tmp_path.iterdir())
    assert outcomes == ["accepted"] * 9 + ["needs_ai"] + ["quarantined"] * 2
