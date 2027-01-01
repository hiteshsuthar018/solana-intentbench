"""Offline v0 benchmark for one native-SOL payment with a supplied synthetic ALT snapshot.

MATCH is conditional on the exact supplied snapshot; it is not authorization or a
claim about the live chain. No RPC, signing, execution or wallet integration.
"""
import argparse
import base64
import binascii
import hashlib
import json
import re
import struct
from pathlib import Path
from intentbench import Cursor, Invalid, MAX_WIRE, SYSTEM, strict_json

ROOT = Path(__file__).parent
PROFILE = "v0-single-writable-recipient-synthetic-alt-v1"
HEX_KEY = re.compile(r"[0-9a-f]{64}")
AMOUNT = re.compile(r"[1-9][0-9]{0,19}")


def key(value):
    if not isinstance(value, str) or not HEX_KEY.fullmatch(value):
        raise Invalid("invalid-key")
    return bytes.fromhex(value)


def decode_snapshot(snapshot, table_key):
    if not isinstance(snapshot, dict) or set(snapshot) != {"table_hex", "addresses_hex"}:
        raise Invalid("missing-or-invalid-snapshot")
    if key(snapshot["table_hex"]) != table_key:
        raise Invalid("lookup-table-mismatch")
    entries = snapshot["addresses_hex"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 256:
        raise Invalid("invalid-table-length")
    resolved = [key(entry) for entry in entries]
    if len(set(resolved)) != len(resolved):
        raise Invalid("duplicate-table-address")
    return resolved


def review(case):
    """Conservatively accept only a one-lookup / one-payment synthetic profile."""
    try:
        intent = case["intent"]
        if not isinstance(intent, dict) or set(intent) != {"payer_hex","recipient_hex","lamports"}:
            raise Invalid("invalid-intent-schema")
        payer, recipient = key(intent["payer_hex"]), key(intent["recipient_hex"])
        amount_text = intent["lamports"]
        if not isinstance(amount_text, str) or not AMOUNT.fullmatch(amount_text):
            raise Invalid("invalid-intent-amount")
        amount = int(amount_text)
        if payer == recipient or payer == SYSTEM or recipient == SYSTEM or amount > 2**64 - 1:
            raise Invalid("invalid-intent")
        wire = case["unsigned_tx_base64"]
        if not isinstance(wire, str) or len(wire) > 1644:
            raise Invalid("wire-size")
        raw = base64.b64decode(wire, validate=True)
        if not raw or len(raw) > MAX_WIRE:
            raise Invalid("wire-size")
        c = Cursor(raw)
        if c.compact() != 1 or any(c.read(64)):
            raise Invalid("unexpected-signature")
        if c.u8() != 0x80:
            raise Invalid("unsupported-version")
        header = (c.u8(), c.u8(), c.u8())
        if header != (1, 0, 1):
            raise Invalid("unexpected-header")
        if c.compact() != 2:
            raise Invalid("unexpected-static-account-count")
        source, program = c.read(32), c.read(32)
        if source != payer or program != SYSTEM:
            raise Invalid("unexpected-payer-or-program")
        c.read(32)  # Blockhash is synthetic; no attempt to validate against a chain.
        if c.compact() != 1:
            raise Invalid("instruction-count")
        if c.u8() != 1 or c.compact() != 2 or c.read(2) != b"\x00\x02":
            raise Invalid("instruction-accounts")
        if c.compact() != 12:
            raise Invalid("unsupported-instruction")
        opcode, value = struct.unpack("<IQ", c.read(12))
        if opcode != 2:
            raise Invalid("unsupported-instruction")
        if c.compact() != 1:
            raise Invalid("lookup-count")
        table_key = c.read(32)
        if c.compact() != 1:
            raise Invalid("lookup-writable-count")
        index = c.u8()
        if c.compact() != 0:
            raise Invalid("unexpected-readonly-lookups")
        if c.i != len(raw):
            raise Invalid("trailing-bytes")
        addresses = decode_snapshot(case.get("lookup_table_snapshot"), table_key)
        if index >= len(addresses):
            raise Invalid("lookup-index-out-of-range")
        loaded = addresses[index]
        if loaded in (source, program) or loaded != recipient:
            raise Invalid("recipient-mismatch")
        if value != amount:
            raise Invalid("amount-mismatch")
        return {"decision": "MATCH", "reason":"exact-v0-payment-given-snapshot",
                "wire_sha256": hashlib.sha256(raw).hexdigest()}
    except (Invalid, KeyError, TypeError, ValueError, OverflowError, binascii.Error) as exc:
        return {"decision": "REVIEW", "reason": str(exc)}


def validate(corpus):
    if not isinstance(corpus, list) or not corpus:
        raise ValueError("empty or invalid corpus")
    fields = {"id", "category", "expected", "why", "intent", "unsigned_tx_base64", "lookup_table_snapshot"}
    seen = set()
    for row in corpus:
        if not isinstance(row, dict) or set(row) != fields:
            raise ValueError("invalid fixture envelope")
        identifier = row["id"]
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", identifier) or identifier in seen:
            raise ValueError("invalid or duplicate fixture ID")
        seen.add(identifier)
        if row["expected"] not in ("MATCH", "REVIEW") or not all(isinstance(row[k], str) and row[k].strip() for k in ("category","why")):
            raise ValueError("invalid fixture metadata")
        if not isinstance(row["intent"], dict) or not isinstance(row["unsigned_tx_base64"], str):
            raise ValueError("invalid fixture payload envelope")


def evaluate(corpus, predictions=None):
    validate(corpus)
    if predictions is None:
        predictions = {row["id"]:review(row) for row in corpus}
    elif not isinstance(predictions, dict) or set(predictions)-{row["id"] for row in corpus}:
        raise ValueError("predictions must use known fixture IDs")
    rows = []
    for case in corpus:
        pred = predictions.get(case["id"])
        actual = pred.get("decision") if isinstance(pred, dict) else None
        if actual not in ("MATCH","REVIEW"):
            actual = "MISSING"
        rows.append({"id":case["id"],"expected":case["expected"],"actual":actual,"pass":actual==case["expected"]})
    return {"profile":PROFILE,"total":len(rows),"passed":sum(r["pass"] for r in rows),
            "false_accepts":sum(r["expected"]=="REVIEW" and r["actual"]=="MATCH" for r in rows),
            "missed_controls":sum(r["expected"]=="MATCH" and r["actual"]!="MATCH" for r in rows),
            "missing":sum(r["actual"]=="MISSING" for r in rows),"cases":rows}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",default=str(ROOT/"fixtures/v0/corpus.json"))
    p.add_argument("--predictions")
    p.add_argument("--output")
    p.add_argument("--export-inputs")
    args=p.parse_args()
    corpus=strict_json(args.corpus)
    validate(corpus)
    if args.export_inputs:
        Path(args.export_inputs).write_text(json.dumps([{k:v for k,v in r.items() if k not in ("expected","category","why")} for r in corpus],indent=2)+"\n")
        return
    report=evaluate(corpus,strict_json(args.predictions) if args.predictions else None)
    encoded=json.dumps(report,indent=2)+"\n"
    if args.output: Path(args.output).write_text(encoded)
    print(encoded,end="")
    raise SystemExit(0 if report["passed"]==report["total"] else 1)


if __name__=="__main__":
    main()
