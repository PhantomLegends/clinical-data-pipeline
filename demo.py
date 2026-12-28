"""Run a short, offline demonstration against the current build and an isolated fixture."""
import csv
import sqlite3
from contextlib import closing
from uuid import uuid4

from api import answer, count
from cohort import EXAMPLE
from pipeline import ROOT, build, FIELDS


def demo():
    print("Study | Adult at first metformin use, diabetes on any date, later HbA1c above 5.7%")
    result = answer(EXAMPLE)
    if "count" in result:
        print(result["answer"])
        for line in result["methods"]:
            print("-", line)
        print(result["interpretation"])
    else:
        print("Result:", result["error"])
    print("\nFault injection | Isolated synthetic copy of the schema")
    folder = ROOT / ("fixture-" + uuid4().hex)
    folder.mkdir()
    try:
        subject = uuid4().hex
        test = [subject, "", "2021-05-03", "4548-4", "numeric", "6.2", "%"]
        rows = {"patients": [[subject, "1990-05-01"]], "conditions": [],
                "medications": [], "observations": [test]}
        faults = [(6,"mg/dL","HbA1c in mg/dL"), (2,"2021-02-30","February 30"),
                  (0,uuid4().hex,"Unknown patient"), (5,"","Empty result"),
                  (5,"NaN","Nonfinite number"), (5,"6.2","Copied row")]
        for col, value, _ in faults:
            bad = test.copy()
            bad[col] = value
            rows["observations"].append(bad)
        for table, fields in FIELDS.items():
            with (folder / (table+".csv")).open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(fields.split())
                writer.writerows(rows[table])
        target = folder / "fixture.sqlite"
        build(folder, target)
        with closing(sqlite3.connect(target)) as db:
            audit = dict(db.execute("SELECT record_number,reason FROM audit WHERE source='observations'"))
        for n, (_, _, label) in enumerate(faults, 2):
            print(f"{label:20} -> rejected ({audit[n]})")
        small = count({"lab":"4548-4","unit":"%","op":"gt","value":5.7}, target)
        if small != {"error":"suppressed"}:
            raise RuntimeError("Privacy check failed")
        print("Small cohort         -> suppressed")
    finally:
        for path in folder.iterdir():
            path.unlink()
        folder.rmdir()


if __name__ == "__main__":
    demo()
