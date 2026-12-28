import unittest
from questions import parse
from insights import explain


class Explanations(unittest.TestCase):
    def test_baseline_and_dates(self):
        question = ("How many patients aged 18 or over when they started metformin, "
                    "with type 2 diabetes, had at least one HbA1c above 5.7% "
                    "after their first metformin date?")
        query, _ = parse(question)
        def baseline(q):
            self.assertEqual(q, {"first":{"drug":"metformin","min_age":18},
                                 "all":[{"diagnosis":"44054006"}]})
            return {"count":100}
        info = explain(query,35,baseline,None)
        self.assertIn("35.0%",info["answer"])
        for text in ["Same-day","44054006","earliest START","any date","4548-4"]:
            self.assertIn(text," ".join(info["methods"]))

    def test_small_remainder(self):
        query, _ = parse("How many patients have asthma?")
        info = explain(query,12,None,lambda:19)
        self.assertNotIn("19 patients",info["answer"])
        self.assertNotIn("%",info["headline"])
        with self.assertRaises(ValueError):
            explain(query,9,None,lambda:19)

    def test_other_drug(self):
        query, _ = parse("How many patients had systolic BP above 130 after ibuprofen?")
        info = explain(query,20,lambda q:{"count":50},None)
        self.assertIn("40.0%",info["answer"])
        self.assertIn("ibuprofen",info["answer"])
        self.assertNotIn("metformin",str(info))
