"""Aggregate cross-check using the original CSV columns and unshifted dates."""
import csv
import json
import sqlite3
from contextlib import closing
from decimal import Decimal

from api import count
from pipeline import RAW, ROOT, DB, FIELDS, input_folder


def rows(source, folder):
    with (folder / (source + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def verify(folder=RAW):
    birth = {r["Id"]: r["BIRTHDATE"] for r in rows("patients", folder)}
    diabetes = {r["PATIENT"] for r in rows("conditions", folder) if r["CODE"] == "44054006"}
    first = {}
    for row in rows("medications", folder):
        if "metformin" in row["DESCRIPTION"].lower():
            pid = row["PATIENT"]
            first[pid] = min(first.get(pid, "9999-12-31"), row["START"][:10])
    eligible = {p for p in first.keys() & diabetes
                if int(first[p].replace("-", "")) - int(birth[p].replace("-", "")) >= 180000}
    selected = {r["PATIENT"] for r in rows("observations", folder)
                if r["PATIENT"] in eligible and r["CODE"] == "4548-4" and r["UNITS"] == "%"
                and r["DATE"][:10] > first[r["PATIENT"]] and Decimal(r["VALUE"]) > Decimal("5.7")}
    expected = {"count": len(selected)} if len(selected) >= 10 else {"error": "suppressed"}
    if count({"research": True}) != expected:
        raise RuntimeError("Research count mismatch or suppressed")
    quality = json.loads((ROOT / "quality.json").read_text())
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute((ROOT / "research.sql").read_text()).fetchone()[0] != len(selected):
            raise RuntimeError("Unshifted versus shifted count mismatch")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("Database integrity failure")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Linkage failure")
        if db.execute("SELECT code FROM observations GROUP BY code HAVING COUNT(DISTINCT unit)>1").fetchone():
            raise RuntimeError("Multiple units")
        for table in FIELDS:
            accepted = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            removed = db.execute("SELECT COUNT(*) FROM audit WHERE source=?", (table,)).fetchone()[0]
            if accepted != quality[table]["accepted"] or accepted + removed != quality[table]["input"]:
                raise RuntimeError("Row reconciliation failed")
    print("Integrity, linkage, units and row totals passed. Independent count matches API.")


if __name__ == "__main__":
    try:
        verify(input_folder())
    except Exception:
        raise SystemExit("Verification failed. Inspect the restricted inputs and rebuild.")
