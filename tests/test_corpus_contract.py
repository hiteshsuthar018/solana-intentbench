import copy
import json
import tempfile
import unittest
from pathlib import Path

from intentbench import evaluate, strict_json, validate_corpus

ROOT = Path(__file__).resolve().parents[1]
DATA = strict_json(ROOT / "fixtures/corpus.json")


class CorpusContractTests(unittest.TestCase):
    def test_fixture_ids_are_unique(self):
        validate_corpus(DATA)
        with self.assertRaisesRegex(ValueError, "duplicate fixture ID"):
            evaluate(DATA + [DATA[0]], {})

    def test_empty_corpus_cannot_pass(self):
        for bad in ([], {}, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate(bad, {})

    def test_invalid_label_is_rejected(self):
        changed = copy.deepcopy(DATA[:1])
        changed[0]["expected"] = "APPROVE"
        with self.assertRaisesRegex(ValueError, "invalid expected decision"):
            validate_corpus(changed)

    def test_non_object_predictions_rejected(self):
        for bad in ([], None, "MATCH"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate(DATA, bad)

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "predictions.json"
            f.write_text('{"exact-100k":{"decision":"MATCH"},"exact-100k":{"decision":"REVIEW"}}')
            with self.assertRaisesRegex(ValueError, "duplicate JSON property"):
                strict_json(f)

    def test_export_has_no_expected_answer_or_metadata(self):
        expected = [{k: r[k] for k in ("id", "intent", "unsigned_tx_base64")} for r in DATA]
        self.assertEqual(strict_json(ROOT / "fixtures/inputs.json"), expected)

    def test_malformed_payloads_stay_valid_fixture_envelopes(self):
        fixture = dict(DATA[0], unsigned_tx_base64="not!base64",
                       intent={"lamports": "-1"}, expected="REVIEW")
        validate_corpus([fixture])

    def test_rationale_and_payload_fields_required(self):
        for key in ("why", "intent", "unsigned_tx_base64"):
            fixture = dict(DATA[0])
            del fixture[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_corpus([fixture])
