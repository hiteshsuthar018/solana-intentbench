"""Independently decode and simulate synthetic v0 ALT fixtures with Solders/LiteSVM.

The provided snapshot is used only to build local synthetic account data. It is
not an authenticated/live snapshot, and no keys or RPC are involved.
"""
import base64
import json
import struct
import sys
from pathlib import Path
import solders
from solders.account import Account
from solders.address_lookup_table_account import ID as ALT_ID, AddressLookupTable, LookupTableMeta
from solders.instruction import AccountMeta, Instruction
from solders.litesvm import LiteSVM
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.system_program import ID, decode_transfer
from solders.transaction import VersionedTransaction
from solders.transaction_metadata import SimulatedTransactionInfo
from v0_lookup_bench import review

ROOT = Path(__file__).parent
SIMULATE = {
    "v0-index-zero", "v0-index-seven", "v0-index-255", "v0-one-lamport",
    "v0-wrong-recipient", "v0-amount-high", "v0-amount-low", "v0-wrong-payer", "v0-snapshot-altered",
    "v0-index-128", "v0-independent-parties"
}


def canonical_pubkey(value):
    # Parse independently through the SDK and compare its byte encoding back
    # to the original string. This enforces canonical text without the
    # reference reviewer's regex or byte parser.
    if not isinstance(value,str):
        raise ValueError("key must be text")
    pubkey=Pubkey.from_bytes(bytes.fromhex(value))
    if bytes(pubkey).hex()!=value:
        raise ValueError("noncanonical key")
    return pubkey


def snapshot_addresses(snapshot, lookup):
    if not isinstance(snapshot, dict) or set(snapshot) != {"table_hex","addresses_hex"}:
        return None
    try:
        expected_table = canonical_pubkey(snapshot["table_hex"])
        entries = snapshot["addresses_hex"]
        if not isinstance(entries, list) or not (1 <= len(entries) <= 256):
            return None
        addresses = [canonical_pubkey(entry) for entry in entries]
        if expected_table != lookup.account_key or len(set(addresses)) != len(addresses):
            return None
        return addresses
    except (TypeError, ValueError, AttributeError):
        return None


def interpret(txn, snapshot):
    """Return independently decoded source, destination, amount, table state or None."""
    msg = txn.message
    if not isinstance(msg, MessageV0) or len(msg.account_keys) != 2 or len(msg.instructions) != 1:
        return None
    if any(bytes(sig) != bytes(64) for sig in txn.signatures) or len(txn.signatures)!=1:
        return None
    header = msg.header
    if (header.num_required_signatures,header.num_readonly_signed_accounts,header.num_readonly_unsigned_accounts) != (1,0,1):
        return None
    if len(msg.address_table_lookups) != 1 or msg.account_keys[1] != ID:
        return None
    lookup = msg.address_table_lookups[0]
    if len(lookup.writable_indexes) != 1 or lookup.readonly_indexes:
        return None
    addresses=snapshot_addresses(snapshot,lookup)
    if addresses is None or lookup.writable_indexes[0] >= len(addresses):
        return None
    ix=msg.instructions[0]
    if ix.program_id_index != 1 or list(ix.accounts) != [0,2] or len(ix.data) != 12:
        return None
    payer=msg.account_keys[0]
    recipient=addresses[lookup.writable_indexes[0]]
    if payer == recipient or payer == ID or recipient == ID:
        return None
    try:
        data=decode_transfer(Instruction(ID,bytes(ix.data),[AccountMeta(payer,True,True),AccountMeta(recipient,False,True)]))
    except ValueError:
        return None
    return data["from_pubkey"],data["to_pubkey"],data["lamports"],lookup.account_key,addresses


def intent_agrees(row, decoded):
    if decoded is None:
        return False
    try:
        intent=row["intent"]
        if set(intent)!={"payer_hex","recipient_hex","lamports"}:
            return False
        payer=canonical_pubkey(intent["payer_hex"])
        recipient=canonical_pubkey(intent["recipient_hex"])
        amount=int(intent["lamports"])
        if not isinstance(intent["lamports"],str) or str(amount)!=intent["lamports"] or not 0<amount<=2**64-1:
            return False
        return (payer,recipient,amount)==decoded[:3]
    except (ValueError,TypeError,KeyError):
        return False


def synthetic_table_data(addresses):
    # ProgramState::LookupTable discriminant and padded ALT metadata, then raw addresses.
    # Independently decode the constructed local data with the SDK before using it.
    data=(struct.pack("<I",1)+bytes(LookupTableMeta())).ljust(56,b"\0")+b"".join(map(bytes,addresses))
    state=AddressLookupTable.deserialize(data)
    assert list(state.addresses)==addresses
    return data


def simulate(txn, decoded):
    payer,recipient,amount,table,addrs=decoded
    svm=LiteSVM().with_sigverify(False).with_blockhash_check(False)
    svm.warp_to_slot(10)
    payer_before=amount+10_000_000
    recipient_before=1_000_000
    table_data=synthetic_table_data(addrs)
    svm.set_account(payer,Account(payer_before,b"",ID))
    svm.set_account(recipient,Account(recipient_before,b"",ID))
    svm.set_account(table,Account(50_000_000,table_data,ALT_ID))
    result=svm.simulate_transaction(txn)
    assert isinstance(result,SimulatedTransactionInfo),str(result)
    post=dict(result.post_accounts())
    credit=post[recipient].lamports-recipient_before
    debit=payer_before-post[payer].lamports
    assert credit==amount and debit>=amount
    assert svm.get_account(payer).lamports==payer_before
    assert svm.get_account(recipient).lamports==recipient_before
    assert bytes(svm.get_account(table).data)==table_data
    return {"status":"SUCCESS","actual_payer_hex":bytes(payer).hex(),"actual_recipient_hex":bytes(recipient).hex(),
            "receiver_delta_lamports":str(credit),"payer_delta_lamports":str(debit),"state_unchanged":True}


def verify():
    corpus=json.loads((ROOT/"fixtures/v0/corpus.json").read_text())
    results=[]
    for row in corpus:
        result={"id":row["id"],"expected":row["expected"],"reference":review(row)["decision"],
                "sdk_deserialized":False,"sdk_sanitized":False,"canonical_roundtrip":False,"sdk_profile_decision":"REVIEW",
                "local_simulation":None}
        decoded=None
        try:
            raw=base64.b64decode(row["unsigned_tx_base64"],validate=True)
            txn=VersionedTransaction.from_bytes(raw)
            result["sdk_deserialized"]=True
            result["canonical_roundtrip"]=bytes(txn)==raw
            txn.sanitize()
            result["sdk_sanitized"]=True
            if result["canonical_roundtrip"]:
                decoded=interpret(txn,row["lookup_table_snapshot"])
            result["sdk_profile_decision"]="MATCH" if intent_agrees(row,decoded) else "REVIEW"
        except (ValueError,TypeError,IndexError,AttributeError) as exc:
            result["sdk_error"]=type(exc).__name__+": "+str(exc)
        assert result["reference"]==result["expected"]==result["sdk_profile_decision"],result
        if row["id"] in SIMULATE:
            assert decoded is not None,row["id"]
            result["local_simulation"]=simulate(txn,decoded)
        results.append(result)
    sims=[r for r in results if r["local_simulation"]]
    assert len(sims)==len(SIMULATE)
    return {"solders_version":solders.__version__,"profile":"v0-single-writable-recipient-synthetic-alt-v1",
            "total":len(results),"sdk_label_agreement":sum(r["expected"]==r["sdk_profile_decision"] for r in results),
            "controls_simulated":sum(r["expected"]=="MATCH" for r in sims),"review_cases_that_simulated":sum(r["expected"]=="REVIEW" for r in sims),
            "signatures_and_blockhash_checks_disabled_for_synthetic_local_tests":True,"cases":results}

if __name__=="__main__":
    out=verify()
    if len(sys.argv)>1:Path(sys.argv[1]).write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps({k:v for k,v in out.items() if k!="cases"},indent=2))
