# E-Rechnung Data Platform

Ingests German e-invoices (UBL, CII, PDF with embedded XML), validates them,
and stores only accepted ones. Portfolio project, developed on Windows.

## Commands
- Install: python -m pip install -e ".[dev]"
- Test: pytest
- Lint: ruff check .
- Generate data: erechnung generate data/synthetic --count 500
- Ingest: erechnung ingest <folder> --db <name>.duckdb
- Report: erechnung report --db <name>.duckdb

## Layout (src/erechnung)
- parsing.py: UBL, CII and PDF parsers
- model.py: format-independent invoice model
- validation.py: subset of EN 16931 rules
- storage.py: DuckDB, statuses, duplicate check
- synthetic.py: test data generator
- cli.py: command line
- tests/: pytest tests

## Rules
- Use Decimal for money, never float
- Parse XML deterministically, never with an LLM
- Treat input files as untrusted: keep DTD, entity and size protections
- Only accepted invoices go into the invoice tables
- MINIMUM and BASIC WL profiles are quarantined
- This is not a conformance validator, so never claim it is
- Never commit data/, *.duckdb or .env
- Never use real personal or company invoices

## How to work
- Read the relevant code and show a plan before editing
- Make one small change at a time
- Add a test for every feature and bug fix
- Run pytest and ruff check . before saying a task is done
- Never weaken or delete a test just to make it pass
- Ask before adding a dependency
- Update README.md when behavior or limits change
- Explain changes in simple terms

## Current status
- Done: ingestion, parsing, basic validation, quarantine
- Next: separate "conflict" from "duplicate"