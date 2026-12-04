import argparse
from collections import Counter
from pathlib import Path

from .storage import connect, ingest_file
from .synthetic import generate


def main() -> None:
    parser = argparse.ArgumentParser(prog="erechnung")
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="create synthetic invoices")
    gen.add_argument("folder", type=Path)
    gen.add_argument("--count", type=int, default=50)
    for name in ("ingest", "report"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--db", default="invoices.duckdb")
        if name == "ingest":
            cmd.add_argument("folder", type=Path)
    args = parser.parse_args()

    if args.command == "generate":
        generate(args.folder, args.count)
        print(f"Wrote synthetic files to {args.folder}")
        return

    con = connect(args.db)
    if args.command == "ingest":
        if not args.folder.is_dir():
            parser.error(f"not a folder: {args.folder}")
        files = sorted(p for p in args.folder.rglob("*") if p.suffix.lower() in (".xml", ".pdf"))
        outcomes = Counter(ingest_file(con, p) for p in files)
        print(dict(outcomes))
    else:
        print("Documents by status")
        for row in con.execute(
            "SELECT status, count(*) FROM documents GROUP BY 1 ORDER BY 1"
        ).fetchall():
            print(f"  {row[0]:<12} {row[1]}")
        print("Open problems")
        for row in con.execute(
            "SELECT file_name, rule, message FROM issues JOIN documents USING (sha256) ORDER BY 1"
        ).fetchall():
            print("  " + " | ".join(row))
