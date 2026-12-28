import csv
import json
import secrets
import shutil
import sqlite3
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import api
from pipeline import build, FIELDS, ROOT


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.folder = ROOT / ("fixture-" + secrets.token_hex(10))
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)
        self.db = self.folder / "test.sqlite"
        self.rows = {name: [] for name in FIELDS}
        for i in range(12):
            pid = f"synthetic-{i}"
            birth = "2000-02-02" if i == 10 else "2000-02-01"
            self.rows["patients"].append([pid, birth])
            self.rows["conditions"].append([pid, "", "2021-01-01", "", "44054006"])
            for day in ["2020-01-01", "2018-02-01"]:
                self.rows["medications"].append([pid, "visit", day, "", "860975"])
            self.rows["observations"].extend([
                [pid, "", "2018-02-01T23:59:59Z", "4548-4", "numeric", "9", "%"],
                [pid, "", "2018-02-02T00:05:00+10:00", "4548-4", "numeric",
                 "5.7" if i == 11 else "5.8", "%"],
            ])
        self.save()

    def save(self):
        for name, fields in FIELDS.items():
            with (self.folder / (name + ".csv")).open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(fields.split())
                w.writerows(self.rows[name])

    def test_same_offset_all_files(self):
        from datetime import date
        build(self.folder, self.db)
        with closing(sqlite3.connect(self.db)) as db:
            records = db.execute("""
                SELECT p.birth_day, c.day, m.day, o.day, m.age
                FROM patients p JOIN conditions c USING(pid)
                JOIN medications m USING(pid) JOIN observations o USING(pid)
                WHERE o.value=9 AND o.day=m.day
            """).fetchall()
        self.assertEqual(len(records), 12)
        for birth, dx, rx, lab, age in records:
            source_birth = "2000-02-02" if age == 17 else "2000-02-01"
            days = [source_birth, "2021-01-01", "2018-02-01", "2018-02-01"]
            offsets = {(date.fromisoformat(out) - date.fromisoformat(raw)).days
                       for raw, out in zip(days, [birth, dx, rx, lab])}
            self.assertEqual(len(offsets), 1)
            self.assertNotIn(0, offsets)

    def test_rejections(self):
        obs = self.rows["observations"]
        obs.append(obs[0])
        for column, value in [(6, "mg/dL"), (2, "2024-02-30"), (0, "foreign"),
                              (5, ""), (5, "NaN")]:
            bad = obs[0].copy()
            bad[column] = value
            obs.append(bad)
        self.save()
        report = build(self.folder, self.db)
        self.assertEqual(report["observations"]["removed"], 6)
        with closing(sqlite3.connect(self.db)) as db:
            audit = db.execute("SELECT record_number,reason FROM audit ORDER BY record_number").fetchall()
            self.assertEqual(audit, list(enumerate(["exact_duplicate", "wrong_unit",
                             "invalid_date", "unknown_patient", "missing_value", "invalid_number"], 25)))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 24)

    def test_research_boundaries_and_privacy(self):
        build(self.folder, self.db)
        self.assertEqual(api.count({"research": True}, self.db), {"count": 10})
        def ids():
            with closing(sqlite3.connect(self.db)) as db:
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                return set(db.execute("SELECT pid FROM patients"))
        original = ids()
        self.assertFalse(any(x in self.db.read_bytes() for x in
                             [b"synthetic-", b"visit", b"2000-02-01"]))
        build(self.folder, self.db)
        self.assertEqual(original, ids())
        self.rows["conditions"].pop(0)
        self.save()
        build(self.folder, self.db)
        self.assertEqual(api.count({"research": True}, self.db), {"error": "suppressed"})

    def test_units_and_schema_failure(self):
        self.rows["observations"].append(["synthetic-1", "", "2019-01-01", "10834-0",
                                          "numeric", "30", "g/L"])
        self.save()
        build(self.folder, self.db)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT value, unit FROM observations WHERE code='10834-0'").fetchone(),
                             (3, "g/dL"))
        (self.folder / "patients.csv").write_text("bad,header")
        with self.assertRaises(ValueError):
            build(self.folder, self.db)
        self.assertEqual(api.count({"drug": "metformin"}, self.db), {"count": 12})

    def test_custom_cohorts(self):
        build(self.folder, self.db)
        first = {"diagnosis": "44054006", "min_age": 20}
        med = {"drug": "metformin", "when": "before", "max_age": 19}
        lab = {"lab": "4548-4", "op": "ge", "value": 9, "unit": "%"}
        cases = [
            ({"first": first, "all": [med, lab]}, {"count": 12}),
            ({"first": first, "all": [dict(med, when="after")]}, {"error": "suppressed"}),
            ({"any": [{"drug": "ibuprofen"}, lab]}, {"count": 12}),
            ({"all": [{"drug": "ibuprofen"}, lab]}, {"error": "suppressed"}),
            ({"first": {"drug": "metformin", "min_age": 18}}, {"count": 11}),
            ({"observation": "4548-4"}, {"count": 12}),
            ({"all": [med]}, {"error": "invalid query"}),
            ({"any": []}, {"error": "invalid query"}),
            ({"first": first, "all": [{"pid": "x"}]}, {"error": "invalid query"}),
            (dict(lab, op="gt OR 1"), {"error": "invalid query"}),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(api.count(query, self.db), expected)

    def test_http(self):
        build(self.folder, self.db)
        real_count = api.count
        with patch.object(api, "DB", self.db), patch.object(api, "count", lambda q: real_count(q, self.db)), api.HTTPServer(
                ("127.0.0.1", 0), api.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with closing(HTTPConnection(*server.server_address, timeout=4)) as client:
                    client.request("GET", "/")
                    self.assertIn(b"Count patients", client.getresponse().read())
                for question, status, total in [
                    ("How many patients have diabetes?", 200, 12),
                    ("How many patients aged 18 or older when first prescribed metformin subsequently had HbA1c above 5.7%?", 200, 10),
                    ("How many patients have HbA1c above 99%?", 403, None),
                    ("Show names of patients with diabetes", 400, None),
                    ("How many patients have diabetes without asthma?", 400, None),
                ]:
                    with closing(HTTPConnection(*server.server_address, timeout=4)) as client:
                        client.request("POST", "/ask", json.dumps(question))
                        res = client.getresponse()
                        self.assertEqual(res.status, status)
                        self.assertEqual(json.loads(res.read()).get("count"), total)
                for query, status, expected in [
                    ({"drug": "Metformin"}, 200, {"count": 12}),
                    ({"diagnosis": "44054006"}, 200, {"count": 12}),
                    ({"lab": "4548-4", "op": "gt", "value": 8, "unit": "%"}, 200, {"count": 12}),
                    ({"diagnosis": "' OR 1=1 --"}, 403, {"error": "suppressed"}),
                    ({"patient": "synthetic-1"}, 400, {"error": "invalid query"}),
                ]:
                    with closing(HTTPConnection(*server.server_address, timeout=4)) as client:
                        client.request("POST", "/count", json.dumps(query))
                        res = client.getresponse()
                        self.assertEqual(res.status, status)
                        self.assertEqual(json.loads(res.read()), expected)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
