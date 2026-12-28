"""Build the restricted SQLite store using only the Python standard library."""
import argparse
import csv
import hashlib
import hmac
import json
import math
import secrets
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "coherent-clinical-data-csv"
PRIVATE = ROOT / "private"
DB = PRIVATE / "clinical.sqlite"


def lookup(filename):
    with (ROOT / filename).open(newline="") as f:
        return list(csv.DictReader(f))


DRUGS = {r["code"]: r["ingredients"] for r in lookup("drugs.csv")}
UNITS = {r["code"]: (r["type"], r["unit"]) for r in lookup("units.csv")}
DIAGNOSES = set((ROOT / "diagnoses.txt").read_text().splitlines())
FIELDS = {
    "patients": "Id BIRTHDATE",
    "conditions": "PATIENT ENCOUNTER START STOP CODE",
    "medications": "PATIENT ENCOUNTER START STOP CODE",
    "observations": "PATIENT ENCOUNTER DATE CODE TYPE VALUE UNITS",
}
SCHEMA = """
CREATE TABLE patients(pid TEXT PRIMARY KEY, birth_day TEXT, death_day TEXT);
CREATE TABLE conditions(pid TEXT REFERENCES patients, encounter TEXT, day TEXT, stop TEXT, code TEXT, age INTEGER);
CREATE TABLE medications(pid TEXT REFERENCES patients, encounter TEXT, day TEXT, stop TEXT,
                         code TEXT, drug TEXT, age INTEGER);
CREATE TABLE observations(pid TEXT REFERENCES patients, encounter TEXT, day TEXT, code TEXT,
                          value REAL, unit TEXT, category_token TEXT, age INTEGER);
CREATE TABLE audit(source TEXT, record_number INTEGER, reason TEXT, PRIMARY KEY(source,record_number));
CREATE TABLE metrics(source TEXT, rule TEXT, affected INTEGER, PRIMARY KEY(source,rule));
"""
INDEXES = """
CREATE INDEX dx ON conditions(code,pid);
CREATE INDEX rx ON medications(drug,pid,day);
CREATE INDEX lab ON observations(code,pid,day,value);
"""


class Reject(Exception):
    pass


def calendar(s):
    try:
        if len(s) == 10:
            return date.fromisoformat(s)
        if s[10] == "T":
            return datetime.fromisoformat(s).date()
    except (IndexError, ValueError):
        pass
    raise Reject("invalid_date")


def lab(code, kind, value, unit, token, counts):
    if code not in UNITS:
        raise Reject("unknown_lab")
    expected, target = UNITS[code]
    if kind != expected:
        raise Reject("wrong_type")
    if not value:
        raise Reject("missing_value")
    if kind == "text":
        if unit != target:
            raise Reject("wrong_unit")
        return None, None if unit in ("", "null") else unit, token("category", code + "|" + value)
    try:
        number = float(value)
    except ValueError:
        raise Reject("invalid_number")
    if not math.isfinite(number):
        raise Reject("invalid_number")
    if unit != target:
        if code == "10834-0" and unit == "g/L":
            number /= 10
            counts["globulin_converted"] += 1
        elif code in ("1742-6", "1920-8", "6768-6") and unit == "[iU]/L":
            counts["enzyme_relabelled"] += 1
        elif code == "33914-3" and unit == "mL/min":
            raise Reject("missing_surface_area_adjustment")
        else:
            raise Reject("wrong_unit")
    return number, target, None


def populate(db, folder, key):
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    people = {}
    report = {}

    @lru_cache(maxsize=65536)
    def token(domain, raw):
        return hmac.new(key, (domain + ":" + raw).encode(), "sha256").hexdigest()[:32]

    def normalize(source, r, counts):
        raw = r.get("Id", r.get("PATIENT"))
        if not raw:
            raise Reject("missing_patient")
        if source == "patients":
            born = calendar(r["BIRTHDATE"])
            if raw in people:
                raise Reject("duplicate_patient" if born == people[raw][1] else "conflicting_birth")
            pid = token("patient", raw)
            shift = timedelta(days=366 + int(token("shift", raw), 16) % 7300)
            death = calendar(r["DEATHDATE"]) if r.get("DEATHDATE") else None
            if death and death < born:
                raise Reject("death_before_birth")
            dates = (born + shift).isoformat(), (death + shift).isoformat() if death else None
            people[raw] = pid, born, shift
            return (pid, *dates)
        if raw not in people:
            raise Reject("unknown_patient")
        pid, born, shift = people[raw]
        enc = token("encounter", r["ENCOUNTER"]) if r["ENCOUNTER"] else None
        day = calendar(r.get("START", r.get("DATE")))
        code = r["CODE"]
        age = day.year - born.year - ((day.month, day.day) < (born.month, born.day))
        base = pid, enc, (day + shift).isoformat()
        if source == "observations":
            return base + (code,) + lab(code, r["TYPE"], r["VALUE"], r["UNITS"], token, counts) + (age,)
        stop = calendar(r["STOP"]) if r["STOP"] else None
        if stop and stop < day:
            raise Reject("stop_before_start")
        base += ((stop + shift).isoformat() if stop else None, code)
        if source == "conditions":
            if code not in DIAGNOSES:
                raise Reject("unknown_diagnosis")
            return base + (age,)
        if code not in DRUGS:
            raise Reject("unknown_drug")
        return base + (DRUGS[code], age)

    for source, fields in FIELDS.items():
        seen = set()
        counts = Counter(input=0, accepted=0, removed=0)
        report[source] = counts
        with (folder / (source + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            header = next(reader, [])
            if len(set(header)) != len(header) or not set(fields.split()) <= set(header):
                raise ValueError("bad schema in " + source)
            insert = None
            for n, row in enumerate(reader, 1):
                counts["input"] += 1
                try:
                    if len(row) != len(header):
                        raise Reject("wrong_width")
                    clean = [x.strip() for x in row]
                    if clean != row:
                        counts["trimmed"] += 1
                    r = dict(zip(header, clean))
                    for field, value in r.items():
                        if not value:
                            counts["blank_" + field] += 1
                    digest = hashlib.sha256(repr(clean).encode()).digest()
                    if digest in seen:
                        raise Reject("exact_duplicate")
                    seen.add(digest)
                    values = normalize(source, r, counts)
                except (Reject, OverflowError) as exc:
                    reason = str(exc) if isinstance(exc, Reject) else "date_overflow"
                    counts["removed"] += 1
                    counts["removed_" + reason] += 1
                    db.execute("INSERT INTO audit VALUES (?,?,?)", (source, n, reason))
                    continue
                if insert is None:
                    insert = f"INSERT INTO {source} VALUES ({','.join('?' for _ in values)})"
                db.execute(insert, values)
                counts["accepted"] += 1
                counts["pseudonymized"] += 1
                counts["dates_shifted"] += 1
                if source != "patients":
                    if any("T" in r.get(k, "") for k in ("START", "STOP", "DATE")):
                        counts["timestamp_to_day"] += 1
                if source == "medications":
                    counts["generic_mapped"] += 1
                if source == "observations":
                    counts["category_tokenized" if values[-2] else "numeric_standardized"] += 1
        db.executemany("INSERT INTO metrics VALUES (?,?,?)",
                       ((source, k, v) for k, v in counts.items()))
        if counts["input"] != counts["accepted"] + counts["removed"]:
            raise RuntimeError("row reconciliation failed")
    db.executescript(INDEXES)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("unlinked record")
    return report


def build(folder=RAW, target=DB):
    target.parent.mkdir(exist_ok=True, parents=True)
    keyfile = target.parent / "secret.key"
    if not keyfile.exists():
        if target.exists():
            raise RuntimeError("Restore the original key before rebuilding")
        with keyfile.open("xb") as f:
            f.write(secrets.token_bytes(32))
    key = keyfile.read_bytes()
    if len(key) != 32:
        raise RuntimeError("invalid key")
    stage = target.parent / (secrets.token_hex(12) + ".sqlite")
    try:
        with closing(sqlite3.connect(stage)) as db:
            report = populate(db, folder, key)
        stage.replace(target)
    finally:
        stage.unlink(missing_ok=True)
    return report


def input_folder():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=RAW, help="Directory containing the four source CSVs")
    return parser.parse_args().data_dir.resolve()


if __name__ == "__main__":
    try:
        result = build(input_folder())
    except (OSError, csv.Error, ValueError, sqlite3.Error, RuntimeError):
        raise SystemExit("Build failed. Check CSV schema, encoding, key and storage. Previous database preserved.")
    (ROOT / "quality.json").write_text(json.dumps(result, indent=2, sort_keys=True))
    from api import count
    print("Build complete. See quality.json")
    print("Research result", json.dumps(count({"research": True})))
