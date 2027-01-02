import copy
import json
import unittest
from pathlib import Path
from v0_lookup_bench import evaluate, review, validate

ROOT=Path(__file__).resolve().parents[1]


class V0LookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus=json.loads((ROOT/"fixtures/v0/corpus.json").read_text())
        cls.by_id={r["id"]:r for r in cls.corpus}

    def test_all_gold_labels(self):
        report=evaluate(self.corpus)
        self.assertEqual(report["total"],34)
        self.assertEqual(report["passed"],34)
        self.assertEqual(report["false_accepts"],0)
        self.assertEqual(report["missed_controls"],0)

    def test_snapshot_changes_same_wire_decision(self):
        exact=self.by_id["v0-index-zero"]
        altered=self.by_id["v0-snapshot-altered"]
        self.assertEqual(exact["unsigned_tx_base64"],altered["unsigned_tx_base64"])
        self.assertEqual(exact["intent"],altered["intent"])
        self.assertEqual(review(exact)["decision"],"MATCH")
        self.assertEqual(review(altered)["decision"],"REVIEW")

    def test_no_snapshot_fails_closed(self):
        for snapshot in (None,{},{"table_hex":"00"*32,"addresses_hex":[]},[]):
            row=copy.deepcopy(self.by_id["v0-index-zero"])
            row["lookup_table_snapshot"]=snapshot
            self.assertEqual(review(row)["decision"],"REVIEW")

    def test_last_index_and_one_lamport(self):
        for case in ("v0-index-255","v0-one-lamport"):
            self.assertEqual(review(self.by_id[case])["decision"],"MATCH")

    def test_unsupported_extra_lookup_or_instruction(self):
        for case in ("v0-extra-loaded","v0-extra-instruction","v0-readonly-recipient","v0-no-lookup","v0-legacy-profile"):
            self.assertEqual(review(self.by_id[case])["decision"],"REVIEW")

    def test_duplicate_and_empty_dataset_rejected(self):
        with self.assertRaises(ValueError):
            validate([])
        with self.assertRaises(ValueError):
            validate([self.corpus[0],self.corpus[0]])

    def test_missing_prediction_is_not_match(self):
        result=evaluate(self.corpus,{})
        self.assertEqual(result["missing"],len(self.corpus))
        self.assertEqual(result["passed"],0)
        self.assertEqual(result["missed_controls"],7)

    def test_invalid_wire_cases(self):
        for case in ("v0-truncated","v0-nonzero-signature","v0-index-out-of-range","v0-wrong-program"):
            self.assertEqual(review(self.by_id[case])["decision"],"REVIEW")

    def test_new_boundary_and_parties_controls(self):
        for case in ("v0-index-128","v0-independent-parties","v0-u64-max-agreement"):
            self.assertEqual(review(self.by_id[case])["decision"],"MATCH")

    def test_canonical_encoding_and_account_order(self):
        for case in ("v0-zero-amount","v0-u64-overflow-intent","v0-leading-zero-intent",
                     "v0-uppercase-intent-key","v0-uppercase-snapshot-key","v0-loaded-payer-alias",
                     "v0-reversed-ix-accounts","v0-trailing-bytes","v0-second-lookup"):
            self.assertEqual(review(self.by_id[case])["decision"],"REVIEW",case)

    def test_invalid_envelope(self):
        for obj in ({"id":"test"},dict(self.corpus[0],expected="ACCEPT"),dict(self.corpus[0],why="")):
            with self.assertRaises(ValueError):
                validate([obj])

    def test_candidate_export_omits_labels(self):
        exported=json.loads((ROOT/"fixtures/v0/inputs.json").read_text())
        self.assertEqual(len(exported),len(self.corpus))
        for row in exported:
            self.assertEqual(set(row),{"id","intent","unsigned_tx_base64","lookup_table_snapshot"})


if __name__=="__main__":
    unittest.main()
