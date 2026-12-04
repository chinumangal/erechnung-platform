"""DuckDB storage. Every file ends up accepted, quarantined, needs_ai or duplicate."""

import hashlib
from pathlib import Path

import duckdb

from .parsing import MAX_BYTES, NoStructuredData, ParseError, parse_document
from .validation import Issue, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    sha256 VARCHAR PRIMARY KEY, file_name VARCHAR, status VARCHAR,
    ingested_at TIMESTAMP DEFAULT current_timestamp);
CREATE TABLE IF NOT EXISTS invoices (
    sha256 VARCHAR, syntax VARCHAR, number VARCHAR, issue_date DATE, due_date DATE,
    type_code VARCHAR, currency VARCHAR, seller_name VARCHAR, seller_vat_id VARCHAR,
    buyer_name VARCHAR, net_total DECIMAL(18,2), tax_total DECIMAL(18,2),
    gross_total DECIMAL(18,2), due_amount DECIMAL(18,2));
CREATE TABLE IF NOT EXISTS invoice_lines (
    sha256 VARCHAR, line_id VARCHAR, description VARCHAR,
    quantity DECIMAL(18,4), net_amount DECIMAL(18,2));
CREATE TABLE IF NOT EXISTS issues (sha256 VARCHAR, rule VARCHAR, message VARCHAR);
"""


def connect(path: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(path)
    con.execute(SCHEMA)
    return con


def ingest_file(con, path: Path) -> str:
    """Process one file atomically and idempotently. Returns the outcome."""
    if path.stat().st_size > MAX_BYTES:
        data, digest = None, _hash_large(path)
    else:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()

    if con.execute("SELECT 1 FROM documents WHERE sha256 = ?", [digest]).fetchone():
        return "skipped"

    invoice, issues = None, []
    try:
        if data is None:
            raise ParseError("file too large")
        invoice = parse_document(data)
        issues = validate(invoice)
        status = "quarantined" if issues else "accepted"
    except NoStructuredData as exc:
        status, issues = "needs_ai", [Issue("PARSE", str(exc))]
    except ParseError as exc:
        status, issues = "quarantined", [Issue("PARSE", str(exc))]

    # Same supplier and invoice number in a different file: hold for review.
    if status == "accepted" and con.execute(
        """SELECT 1 FROM invoices i JOIN documents d USING (sha256)
           WHERE d.status = 'accepted' AND i.number = ?
             AND coalesce(i.seller_vat_id, i.seller_name) = ?""",
        [invoice.number, invoice.seller_vat_id or invoice.seller_name],
    ).fetchone():
        status = "duplicate"
        issues = [Issue("DUPLICATE", "invoice number already accepted for this seller")]

    con.begin()
    try:
        con.execute(
            "INSERT INTO documents (sha256, file_name, status) VALUES (?, ?, ?)",
            [digest, path.name, status],
        )
        for issue in issues:
            con.execute("INSERT INTO issues VALUES (?, ?, ?)", [digest, issue.rule, issue.message])
        # Only accepted invoices reach the analytical tables.
        if status == "accepted":
            _insert_invoice(con, digest, invoice)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return status


def _hash_large(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _insert_invoice(con, digest, inv):
    con.execute(
        "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [digest, inv.syntax, inv.number, inv.issue_date, inv.due_date, inv.type_code,
         inv.currency, inv.seller_name, inv.seller_vat_id, inv.buyer_name, inv.net_total,
         inv.tax_total, inv.gross_total, inv.due_amount],
    )
    for line in inv.lines:
        con.execute(
            "INSERT INTO invoice_lines VALUES (?, ?, ?, ?, ?)",
            [digest, line.line_id, line.description, line.quantity, line.net_amount],
        )
