import json, unittest
from pathlib import Path
from intentbench import review,evaluate
DATA=json.loads((Path(__file__).parent.parent/"fixtures/corpus.json").read_text())
class TestIntentBench(unittest.TestCase):
    def test_manual_labels(self):
        p={x["id"]:review(x) for x in DATA}
        r=evaluate(DATA,p)
        self.assertEqual(r["passed"],len(DATA))
        self.assertEqual(r["unsafe_accepts"],0)
        self.assertEqual(r["missing"],0)
    def test_always_match_baseline(self):
        r=evaluate(DATA,{x["id"]:{"decision":"MATCH"} for x in DATA})
        self.assertEqual(r["unsafe_accepts"],20)
        self.assertEqual(r["passed"],4)
    def test_always_review_baseline(self):
        r=evaluate(DATA,{x["id"]:{"decision":"REVIEW"} for x in DATA})
        self.assertEqual(r["missed_valid"],4)
    def test_missing_never_passes(self):
        self.assertEqual(evaluate(DATA,{})["missing"],24)
    def test_empty_and_bad_base64_rejected(self):
        for value in ("","bad?","A"*2000):
            case=dict(DATA[0],unsigned_tx_base64=value)
            self.assertEqual(review(case)["decision"],"REVIEW")
    def test_intent_schema_is_strict(self):
        for amount in (100000.0, True, 100000, "0100000", "1e5", "18446744073709551616"):
            case=dict(DATA[0],intent=dict(DATA[0]["intent"],lamports=amount))
            self.assertEqual(review(case)["decision"],"REVIEW")
    def test_no_unknown_prediction_ids(self):
        with self.assertRaises(ValueError): evaluate(DATA,{"bad":{"decision":"MATCH"}})
if __name__=="__main__": unittest.main()
