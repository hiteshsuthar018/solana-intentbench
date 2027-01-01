"""Construct deterministic, unsigned synthetic v0 transactions using Solders."""
import base64, copy, hashlib, json
from pathlib import Path
from solders.address_lookup_table_account import AddressLookupTableAccount
from solders.hash import Hash
from solders.instruction import CompiledInstruction
from solders.message import MessageHeader, MessageV0, MessageAddressTableLookup, Message
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.system_program import ID, TransferParams, transfer
from solders.transaction import VersionedTransaction
from v0_lookup_bench import validate

ROOT=Path(__file__).parent
def pub(label): return Pubkey.from_bytes(hashlib.sha256(("intentbench-v0:"+label).encode()).digest())
def hx(pubkey): return bytes(pubkey).hex()
P,R,F,T,U=map(pub,["payer","recipient","other","table","other-table"])
BLOCK=Hash.from_bytes(hashlib.sha256(b"synthetic-offline-v0-blockhash").digest())
N=100_000
def transfer_ix(payer,recipient,amount):
    return transfer(TransferParams(from_pubkey=payer,to_pubkey=recipient,lamports=amount))
def compile_msg(payer,receiver,amount,addresses,table=T,extra=False):
    ix=transfer_ix(payer,receiver,amount)
    return MessageV0.try_compile(payer,[ix,ix] if extra else [ix],[AddressLookupTableAccount(table,addresses)],BLOCK)
def wire(msg,sig=None):
    return base64.b64encode(bytes(VersionedTransaction.populate(msg,[sig or Signature.default()]))).decode()
def snapshot(addresses,table=T):
    return {"table_hex":hx(table),"addresses_hex":[hx(a) for a in addresses]}
def changed(msg,*,header=None,keys=None,instructions=None,lookups=None):
    return MessageV0(header if header is not None else msg.header,
                     keys if keys is not None else msg.account_keys,msg.recent_blockhash,
                     instructions if instructions is not None else msg.instructions,
                     lookups if lookups is not None else msg.address_table_lookups)
def build():
    addresses=[R,F,pub("spare")]
    msg=compile_msg(P,R,N,addresses); normal=wire(msg); snap=snapshot(addresses)
    intent={"payer_hex":hx(P),"recipient_hex":hx(R),"lamports":str(N)}
    rows=[]
    def add(id,expected,why,*,encoded=normal,table_snapshot=snap,override=None,category="v0-alt"):
        rows.append({"id":id,"category":category,"expected":expected,"why":why,
                     "intent":dict(intent,**(override or {})),"unsigned_tx_base64":encoded,
                     "lookup_table_snapshot":copy.deepcopy(table_snapshot)})
    add("v0-index-zero","MATCH","Single writable recipient at index zero agrees with supplied snapshot.")
    a=[pub(f"padding-{i}") for i in range(7)]+[R]
    add("v0-index-seven","MATCH","Recipient at a nonzero index agrees with supplied snapshot.",encoded=wire(compile_msg(P,R,N,a)),table_snapshot=snapshot(a))
    a=[pub(f"boundary-{i}") for i in range(255)]+[R]
    add("v0-index-255","MATCH","Last legal index in a full synthetic table.",encoded=wire(compile_msg(P,R,N,a)),table_snapshot=snapshot(a))
    add("v0-one-lamport","MATCH","Minimum positive amount.",encoded=wire(compile_msg(P,R,1,addresses)),override={"lamports":"1"})
    add("v0-wrong-recipient","REVIEW","Valid transaction loads a different recipient.",encoded=wire(compile_msg(P,F,N,addresses)))
    add("v0-amount-high","REVIEW","Valid transaction transfers an extra lamport.",encoded=wire(compile_msg(P,R,N+1,addresses)))
    add("v0-amount-low","REVIEW","Valid transaction transfers one lamport too little.",encoded=wire(compile_msg(P,R,N-1,addresses)))
    add("v0-wrong-payer","REVIEW","Valid wire uses an unintended fee payer and source.",encoded=wire(compile_msg(F,R,N,addresses)))
    add("v0-snapshot-altered","REVIEW","Same unsigned bytes resolve to the wrong recipient in the supplied changed snapshot.",table_snapshot=snapshot([F,R,pub("spare")]))
    add("v0-no-snapshot","REVIEW","Cannot resolve address table without supplied snapshot.",table_snapshot=None)
    add("v0-wrong-table","REVIEW","Snapshot belongs to another table.",table_snapshot=snapshot(addresses,U))
    add("v0-duplicate-table-address","REVIEW","Conservatively reject ambiguous duplicate addresses in the snapshot.",table_snapshot=snapshot([R,F,F]))
    add("v0-index-out-of-range","REVIEW","Lookup references absent slot of supplied snapshot.",encoded=wire(changed(msg,lookups=[MessageAddressTableLookup(T,bytes([19]),b"")])))
    add("v0-readonly-recipient","REVIEW","A transfer recipient must be writable.",encoded=wire(changed(msg,lookups=[MessageAddressTableLookup(T,b"",bytes([0]))])))
    add("v0-extra-loaded","REVIEW","Additional loaded account is outside one-recipient scope.",encoded=wire(changed(msg,lookups=[MessageAddressTableLookup(T,bytes([0]),bytes([1]))])))
    add("v0-no-lookup","REVIEW","A v0 transfer with inline recipient is outside this profile.",encoded=wire(MessageV0.try_compile(P,[transfer_ix(P,R,N)],[],BLOCK)))
    add("v0-extra-instruction","REVIEW","Two transfers are outside single-payment scope.",encoded=wire(compile_msg(P,R,N,addresses,extra=True)))
    add("v0-nonzero-signature","REVIEW","Opaque nonzero synthetic bytes violate unsigned-only contract.",encoded=wire(msg,Signature.from_bytes(bytes([1])+bytes(63))))
    add("v0-truncated","REVIEW","Truncated serialized lookup index vector.",encoded=base64.b64encode(base64.b64decode(normal)[:-1]).decode())
    add("v0-wrong-program","REVIEW","Instruction program is not System Program.",encoded=wire(changed(msg,keys=[P,pub("other-program")])))
    add("v0-no-decimal-intent","REVIEW","Intent amounts must be integer lamport strings.",override={"lamports":"100000.0"})
    add("v0-legacy-profile","REVIEW","Legacy transfer is outside this separate v0 lookup profile.",encoded=wire(Message.new_with_blockhash([transfer_ix(P,R,N)],P,BLOCK)))
    validate(rows)
    return rows

if __name__=="__main__":
    (ROOT/"fixtures/v0/corpus.json").write_text(json.dumps(build(),indent=2)+"\n")
