# E-Rechnung Data Platform

Ingests e-invoices (UBL, CII, PDF with embedded XML), checks them, and stores only the clean ones.

**Kurz auf Deutsch:** Die Plattform liest E-Rechnungen ein, prüft sie auf Plausibilität und
legt fehlerhafte Belege zur Prüfung zur Seite.

## Quick start (Python 3.11+)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
erechnung generate data/inbox
erechnung ingest data/inbox
erechnung report
pytest
```

## Flow

```
file -> hash (skip if seen) -> parse (no LLM) -> rules -> accepted | quarantined | duplicate
                                   |
                          PDF without XML -> needs_ai (next milestones)
```

## Checked against official samples

All 86 XML files in the `business-cases` and `technical-cases` folders of the
[KoSIT XRechnung test suite](https://github.com/itplr-kosit/xrechnung-testsuite) parse and pass
the rule subset (checked on 2026-12-04). This does not show that every field is read correctly.

## Design decisions

- Structured formats are parsed deterministically; AI is kept for unstructured PDFs.
- Money is `Decimal` in code and `DECIMAL` in the database, never float.
- XML with a DTD is rejected, and entity resolution and network access are off.
- Only accepted invoices reach the analytical tables.

## Known limits

- Validation covers a small subset of EN 16931 and is **not** a conformance check.
- Synthetic files are simplified and not conformant XRechnung or ZUGFeRD.
- Third-party payments (XRechnung extension) are handled for UBL only.
- Document-level allowance details and several optional fields are not parsed.
- Single-process ingestion; no service, authentication or retention handling.

## Roadmap

- [x] Ingestion, parsing, basic validation
- [x] Run against the KoSIT test invoices
- [ ] Official validator (KoSIT)
- [ ] Postgres, dbt models, orchestration, CI
- [ ] PDF extraction with evaluation (rules vs local vs cloud model)
- [ ] MCP server and human approval screen
- [ ] Deployment and demo
