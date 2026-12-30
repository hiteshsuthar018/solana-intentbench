"""Independent codec and local VM proof for synthetic fixtures; NEVER connects to RPC."""
import base64, json, sys
from pathlib import Path
import solders
from solders.account import Account
from solders.instruction import Instruction, AccountMeta
from solders.litesvm import LiteSVM
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import ID, decode_transfer
from solders.transaction import VersionedTransaction
from solders.transaction_metadata import SimulatedTransactionInfo
from intentbench import review
ROOT=Path(__file__).parent
def verify():
    results=[]
    for row in json.loads((ROOT/"fixtures/corpus.json").read_text()):
        raw=base64.b64decode(row["unsigned_tx_base64"])
        outcome={"id":row["id"],"expected_intent":row["expected"],"reference":review(row)["decision"],"sdk_deserialized":False,
                 "sdk_sanitized":False,"canonical_roundtrip":False,"sdk_intent_agreement":None,"local_simulation":None}
        try:
            txn=VersionedTransaction.from_bytes(raw)
            outcome["sdk_deserialized"]=True
            outcome["canonical_roundtrip"]=bytes(txn)==raw
            txn.sanitize()
            outcome["sdk_sanitized"]=True
            msg=txn.message
            if isinstance(msg,Message) and len(msg.instructions)==1:
                ix=msg.instructions[0]
                if msg.account_keys[ix.program_id_index]==ID and len(ix.accounts)==2:
                    src,dst=[msg.account_keys[i] for i in ix.accounts]
                    try:
                        decoded=decode_transfer(Instruction(ID,bytes(ix.data),[AccountMeta(src,True,True),AccountMeta(dst,False,True)]))
                        exact=(bytes(decoded["from_pubkey"]).hex()==row["intent"]["payer_hex"] and
                               bytes(decoded["to_pubkey"]).hex()==row["intent"]["recipient_hex"] and
                               decoded["lamports"]==int(row["intent"]["lamports"]))
                        outcome["sdk_intent_agreement"]=exact
                    except ValueError:
                        pass
            if row["expected"]=="MATCH":
                assert outcome["sdk_intent_agreement"] is True
                assert outcome["canonical_roundtrip"]
                # Entirely in-memory synthetic balances, never on devnet/mainnet.
                amount=int(row["intent"]["lamports"])
                payer=Pubkey.from_bytes(bytes.fromhex(row["intent"]["payer_hex"]))
                receiver=Pubkey.from_bytes(bytes.fromhex(row["intent"]["recipient_hex"]))
                svm=LiteSVM().with_sigverify(False).with_blockhash_check(False)
                payer_before=amount+10_000_000
                receiver_before=1_000_000
                svm.set_account(payer,Account(payer_before,b"",ID))
                svm.set_account(receiver,Account(receiver_before,b"",ID))
                result=svm.simulate_transaction(txn)
                assert isinstance(result,SimulatedTransactionInfo), str(result)
                post=dict(result.post_accounts())
                debit=payer_before-post[payer].lamports
                credit=post[receiver].lamports-receiver_before
                # Check state changes independently; state itself remains unchanged because this is simulation.
                assert credit==amount
                # Fee may be included; require exact documented fee semantics when API exposes fee.
                fee=getattr(result.meta(),"fee",None)
                if callable(fee): assert debit==amount+fee()
                else: assert debit>=amount
                assert svm.get_account(payer).lamports==payer_before
                assert svm.get_account(receiver).lamports==receiver_before
                outcome["local_simulation"]={"receiver_delta_lamports":str(credit),"payer_delta_lamports":str(debit),
                  "state_unchanged":True,"signatures_and_blockhash_checks_disabled_for_synthetic_local_test":True}
        except Exception as exc:
            outcome["sdk_or_simulation_error"]=type(exc).__name__+": "+str(exc)
            if row["expected"]=="MATCH": raise
        results.append(outcome)
    # Independently show that executable format and intent agreement are distinct.
    for row in results:
        if row["id"] in ("wrong-recipient","wrong-payer","amount-too-high","amount-too-low"):
            assert row["sdk_sanitized"] and row["sdk_intent_agreement"] is False
    return {"solders_version":solders.__version__,"cases":results,
            "controls_simulated":sum(r["local_simulation"] is not None for r in results),
            "sdk_sanitized":sum(r["sdk_sanitized"] for r in results),
            "canonical_roundtrips":sum(r["canonical_roundtrip"] for r in results)}
if __name__=="__main__":
    result=verify(); out=json.dumps(result,indent=2)+"\n"
    if len(sys.argv)>1: Path(sys.argv[1]).write_text(out)
    print(json.dumps({k:v for k,v in result.items() if k!="cases"},indent=2))
