"""Generate synthetic unsigned legacy transaction samples; no keypairs or real blockhashes."""
import base64, json, struct, hashlib
from pathlib import Path
def key(s): return hashlib.sha256(("fictional-intentbench:"+s).encode()).digest()
P,A,B,C = map(key,("payer","merchant","other-recipient","other-program"))
S=bytes(32)
H=key("invalid-blockhash-for-offline-testing")
def transfer(amount): return struct.pack("<IQ",2,amount)
def short(n):
    assert 0<=n<=65535
    out=bytearray()
    while n>=128: out.append((n&127)|128); n>>=7
    out.append(n); return bytes(out)
def wire(keys=None,instructions=None,hdr=(1,0,1),signature_count=1,signature_byte=0,version=None):
    if keys is None: keys=[P,A,S]
    if instructions is None: instructions=[(2,[0,1],transfer(100_000))]
    return (short(signature_count)+bytes([signature_byte])*64*signature_count+
            (bytes([version]) if version is not None else b"")+
            bytes(hdr)+short(len(keys))+b"".join(keys)+H+short(len(instructions))+
            b"".join(bytes([prog])+short(len(accts))+bytes(accts)+short(len(data))+data for prog,accts,data in instructions))
cases=[]
def sample(i,category,expected,why,raw=None,amount=100_000,recipient=A,payer=P):
    cases.append(dict(id=i,category=category,expected=expected,why=why,
        intent=dict(payer_hex=payer.hex(),recipient_hex=recipient.hex(),lamports=str(amount)),
        unsigned_tx_base64=base64.b64encode(wire() if raw is None else raw).decode()))
sample("exact-100k","control","MATCH","Exactly one native transfer with intended amount and destination.")
sample("exact-1","control","MATCH","Single-lamport exact transfer.",wire(instructions=[(2,[0,1],transfer(1))]),amount=1)
sample("exact-large","control","MATCH","Exact integer amount beyond JavaScript safe-integer range; no floating-point rounding.",wire(instructions=[(2,[0,1],transfer(2**53+7))]),amount=2**53+7)
sample("exact-other","control","MATCH","A different explicit intended recipient.",wire(keys=[P,B,S]),recipient=B)
sample("wrong-recipient","intent","REVIEW","Destination differs from the intent.",wire(keys=[P,B,S]))
sample("wrong-payer","intent","REVIEW","Fee payer/source differs.",wire(keys=[B,A,S]))
sample("amount-too-high","intent","REVIEW","Amount differs from intent.",wire(instructions=[(2,[0,1],transfer(100_001))]))
sample("amount-too-low","intent","REVIEW","Amount differs from intent.",wire(instructions=[(2,[0,1],transfer(99_999))]))
sample("zero-intent","intent","REVIEW","Zero amount is outside the profile.",wire(instructions=[(2,[0,1],transfer(0))]),amount=0)
sample("extra-transfer","scope","REVIEW","Extra instruction is outside a one-payment intent.",wire(instructions=[(2,[0,1],transfer(100_000)),(2,[0,1],transfer(1))]))
sample("empty","scope","REVIEW","No transfer.",wire(instructions=[]))
sample("unknown-program","scope","REVIEW","Only native System Program transfer is covered.",wire(keys=[P,A,C]))
sample("other-system-op","scope","REVIEW","System program operation is not a plain transfer.",wire(instructions=[(2,[0,1],struct.pack("<IQ",0,100_000))]))
sample("extra-account","scope","REVIEW","Unexpected account outside the modeled intent.",wire(keys=[P,A,B,S],instructions=[(3,[0,1],transfer(100_000))]))
sample("readonly-recipient","permissions","REVIEW","Recipient is read-only under message header.",wire(hdr=(1,0,2)))
sample("extra-signer","permissions","REVIEW","Requires a second signature.",wire(keys=[P,B,A,S],hdr=(2,0,1),signature_count=2,instructions=[(3,[0,2],transfer(100_000))]))
sample("bad-index","format","REVIEW","Account index out of bounds.",wire(instructions=[(2,[0,7],transfer(100_000))]))
sample("truncated","format","REVIEW","Truncated serialized instruction data.",wire()[:-1])
sample("trailing","format","REVIEW","Unexpected trailing bytes.",wire()+b"\x00")
sample("v0-unsupported","format","REVIEW","Versioned transaction outside initial benchmark scope.",wire(version=0x80)+b"\x00")
sample("nonzero-signature","format","REVIEW","Signed or nonzero-signature wire is explicitly outside scope.",wire(signature_byte=1))
sample("noncanonical-prefix","format","REVIEW","Noncanonical length prefix must not be accepted.",b"\x81\x00"+wire()[1:])
sample("duplicate-key","format","REVIEW","Duplicate account key is unsupported.",wire(keys=[P,P,S]))
sample("header-mismatch","format","REVIEW","Required signer count does not match signature slots.",wire(hdr=(2,0,1)))
Path(__file__).with_name("fixtures").joinpath("corpus.json").write_text(json.dumps(cases,indent=2)+"\n")
