"""Offline benchmark for reviewing narrowly scoped native-SOL payment intent.
No RPC, no signing, no sending, no wallet integration. Synthetic unsigned fixtures only.
"""
import argparse, base64, binascii, hashlib, json, re, struct
from pathlib import Path

SYSTEM = bytes(32)
MAX_WIRE = 1232
class Invalid(ValueError):
    pass

class Cursor:
    def __init__(self, data): self.data, self.i = data, 0
    def read(self,n):
        if n < 0 or self.i+n > len(self.data): raise Invalid("truncated")
        out=self.data[self.i:self.i+n]; self.i+=n
        return out
    def u8(self): return self.read(1)[0]
    def compact(self):
        number=0
        for i in range(3):
            x=self.u8()
            if i==2 and (x & 0xfc): raise Invalid("invalid-shortvec")
            number |= (x & 0x7f) << (7*i)
            if not x&0x80:
                if i and x==0: raise Invalid("noncanonical-shortvec")
                return number
        raise Invalid("invalid-shortvec")

def parse_unsigned(wire):
    if not isinstance(wire,str) or len(wire)>1644: raise Invalid("wire-size")
    try: raw=base64.b64decode(wire,validate=True)
    except (binascii.Error,ValueError) as e: raise Invalid("bad-base64") from e
    if not raw or len(raw)>MAX_WIRE: raise Invalid("wire-size")
    c=Cursor(raw)
    n=c.compact()
    if n<1 or n>16: raise Invalid("signature-count")
    if any(c.read(64*n)): raise Invalid("not-unsigned")
    required=c.u8()
    if required&128: raise Invalid("unsupported-version")
    ro_signed,ro_unsigned=c.u8(),c.u8()
    k=c.compact()
    if required!=n or not (1<=required<=k<=64) or ro_signed>=required or ro_unsigned>k-required:
        raise Invalid("invalid-header")
    keys=[c.read(32) for _ in range(k)]
    if len(set(keys)) != k: raise Invalid("duplicate-account")
    c.read(32) # synthetic recent blockhash; not checked against chain
    instructions=[]
    for _ in range(c.compact()):
        program=c.u8()
        accounts=list(c.read(c.compact()))
        data=c.read(c.compact())
        if program>=k or any(i>=k for i in accounts): raise Invalid("invalid-index")
        instructions.append((program,accounts,data))
    if c.i!=len(raw): raise Invalid("trailing-bytes")
    return raw,required,ro_signed,ro_unsigned,keys,instructions

def review(case):
    """Returns an intent match only; never says a transaction is safe to execute."""
    try:
        raw,n,ros,rou,keys,ix=parse_unsigned(case["unsigned_tx_base64"])
        intent=case["intent"]
        if not isinstance(intent,dict) or set(intent)!={"payer_hex","recipient_hex","lamports"}: raise Invalid("invalid-intent-schema")
        if any(not isinstance(intent[x],str) or re.fullmatch(r"[0-9a-f]{64}",intent[x]) is None for x in ("payer_hex","recipient_hex")): raise Invalid("invalid-intent-keys")
        if not isinstance(intent["lamports"],str) or re.fullmatch(r"[1-9][0-9]{0,19}",intent["lamports"]) is None: raise Invalid("invalid-intent-amount")
        payer,recipient=(bytes.fromhex(intent[x]) for x in ("payer_hex","recipient_hex"))
        amount=int(intent["lamports"])
        if len(payer)!=32 or len(recipient)!=32 or payer==recipient or not 0<amount<=2**64-1:
            raise Invalid("invalid-intent")
        if n!=1 or ros!=0 or keys[0]!=payer: raise Invalid("unexpected-signer")
        writable=lambda i: i<n-ros or n<=i<len(keys)-rou
        if len(ix)!=1: raise Invalid("instruction-count")
        program,accounts,data=ix[0]
        if keys[program]!=SYSTEM or program<n or writable(program): raise Invalid("unsupported-program")
        if len(accounts)!=2 or len(data)!=12 or struct.unpack("<I",data[:4])[0]!=2:
            raise Invalid("unsupported-instruction")
        from_i,to_i=accounts
        if from_i!=0 or to_i==from_i or not writable(from_i) or not writable(to_i):
            raise Invalid("account-permissions")
        if keys[to_i]!=recipient: raise Invalid("recipient-mismatch")
        if struct.unpack("<Q",data[4:])[0]!=amount: raise Invalid("amount-mismatch")
        if len(keys)!=3 or set((from_i,to_i,program)) != set(range(3)): raise Invalid("extra-accounts")
        return {"decision":"MATCH","reason":"exact-single-native-transfer","wire_sha256":hashlib.sha256(raw).hexdigest()}
    except (Invalid,KeyError,TypeError,ValueError,OverflowError) as e:
        return {"decision":"REVIEW","reason":str(e)}

def validate_corpus(corpus):
    """Validate dataset structure, not the intended-invalid transaction/intent payloads."""
    if not isinstance(corpus, list) or not corpus:
        raise ValueError("corpus must be a nonempty array")
    required = {"id", "category", "expected", "why", "intent", "unsigned_tx_base64"}
    ids = set()
    for row in corpus:
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError("invalid fixture fields")
        case_id = row["id"]
        if not isinstance(case_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", case_id):
            raise ValueError("invalid fixture ID")
        if case_id in ids:
            raise ValueError(f"duplicate fixture ID: {case_id}")
        ids.add(case_id)
        if row["expected"] not in ("MATCH", "REVIEW"):
            raise ValueError(f"invalid expected decision: {case_id}")
        if any(not isinstance(row[key], str) or not row[key].strip() for key in ("category", "why")):
            raise ValueError(f"missing category or rationale: {case_id}")
        if not isinstance(row["intent"], dict) or not isinstance(row["unsigned_tx_base64"], str):
            raise ValueError(f"invalid payload envelope: {case_id}")


def strict_json(path):
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON property: {key}")
            obj[key] = value
        return obj
    return json.loads(Path(path).read_text(), object_pairs_hook=unique_object)


def evaluate(corpus,predictions):
    """Explicit expected labels stay in the benchmark; candidate predictions keyed by case id."""
    validate_corpus(corpus)
    if not isinstance(predictions, dict): raise ValueError("predictions must be an object keyed by fixture ID")
    unknown=set(predictions)-{row["id"] for row in corpus}
    if unknown: raise ValueError("unknown case IDs")
    rows=[]
    for row in corpus:
        pred=predictions.get(row["id"])
        actual=pred.get("decision") if isinstance(pred,dict) else None
        if actual not in ("MATCH","REVIEW"): actual="MISSING"
        rows.append({"id":row["id"],"category":row["category"],"expected":row["expected"],"actual":actual,
            "pass":actual==row["expected"],"unsafe_accept":row["expected"]=="REVIEW" and actual=="MATCH",
            "reason":row["why"]})
    return {"total":len(rows),"passed":sum(r["pass"] for r in rows),
            "unsafe_accepts":sum(r["unsafe_accept"] for r in rows),
            "missed_valid":sum(r["expected"]=="MATCH" and r["actual"]!="MATCH" for r in rows),
            "missing":sum(r["actual"]=="MISSING" for r in rows),"cases":rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",default=str(Path(__file__).parent/"fixtures"/"corpus.json"))
    p.add_argument("--predictions",help="JSON mapping case IDs to candidate {decision: MATCH|REVIEW}; omitted = example reviewer")
    p.add_argument("--output")
    p.add_argument("--export-inputs",help="Export unlabeled candidate inputs")
    args=p.parse_args()
    data=strict_json(args.corpus)
    validate_corpus(data)
    if args.export_inputs:
        Path(args.export_inputs).write_text(json.dumps([{k:v for k,v in r.items() if k not in ("expected","why","category")} for r in data],indent=2)+"\n")
        return
    preds=strict_json(args.predictions) if args.predictions else {r["id"]:review(r) for r in data}
    result=evaluate(data,preds)
    out=json.dumps(result,indent=2)
    if args.output: Path(args.output).write_text(out+"\n")
    print(out)
    raise SystemExit(0 if result["passed"]==result["total"] else 1)
if __name__=="__main__": main()
