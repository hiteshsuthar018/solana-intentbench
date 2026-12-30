"""Compare runtime validity to explicit payment intent in an isolated synthetic VM."""
import base64, json, sys
from pathlib import Path
from solders.account import Account
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.system_program import ID, decode_transfer
from solders.instruction import AccountMeta, Instruction
from solders.transaction import VersionedTransaction
from solders.transaction_metadata import SimulatedTransactionInfo
from intentbench import review

def demo():
    data=json.loads((Path(__file__).parent/"fixtures/corpus.json").read_text())
    selected={"exact-100k","wrong-recipient","amount-too-high","amount-too-low"}
    rows=[]
    for case in (c for c in data if c["id"] in selected):
        tx=VersionedTransaction.from_bytes(base64.b64decode(case["unsigned_tx_base64"]))
        tx.sanitize()
        msg=tx.message; ix=msg.instructions[0]
        source,dest=(msg.account_keys[i] for i in ix.accounts)
        parsed=decode_transfer(Instruction(ID,bytes(ix.data),[AccountMeta(source,True,True),AccountMeta(dest,False,True)]))
        # Synthetic in-memory accounts only. Checks disabled only for these dummy unsigned bytes.
        vm=LiteSVM().with_sigverify(False).with_blockhash_check(False)
        initial_source=10_000_000; initial_destination=1_000_000
        vm.set_account(source,Account(initial_source,b"",ID))
        vm.set_account(dest,Account(initial_destination,b"",ID))
        result=vm.simulate_transaction(tx)
        assert isinstance(result,SimulatedTransactionInfo),str(result)
        credit=dict(result.post_accounts())[dest].lamports-initial_destination
        assert credit==parsed["lamports"]
        assert vm.get_account(source).lamports==initial_source
        assert vm.get_account(dest).lamports==initial_destination
        verdict=review(case)["decision"]
        assert verdict==case["expected"]
        rows.append({"case":case["id"],"runtime_simulation":"SUCCESS","intent_review":verdict,
            "expected_recipient_credited":bytes(dest).hex()==case["intent"]["recipient_hex"],
            "intended_lamports":case["intent"]["lamports"],"actual_simulated_recipient_credit_lamports":str(credit),
            "local_state_unchanged":True})
    assert len(rows)==4
    assert sum(r["intent_review"]=="REVIEW" for r in rows)==3
    return {"profile":"synthetic unsigned legacy single SOL transfers","description":"Valid runtime execution does not prove intent agreement. No real account, transaction, signature, RPC or funds.",
            "rows":rows}
if __name__=="__main__":
    data=demo(); out=json.dumps(data,indent=2)+"\n"
    if len(sys.argv)>1: Path(sys.argv[1]).write_text(out)
    print(out)
