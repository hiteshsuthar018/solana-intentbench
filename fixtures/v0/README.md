# v0 synthetic lookup-table profile

This is separate from the original legacy transaction profile. There are 22 manually labeled cases: four MATCH controls and 18 REVIEW cases. The cases exercise address resolution (including index 255), amount and payer agreement, changed/missing snapshots, wrong table key, invalid/extra/readonly lookups, unexpected format and malformed wire data. All transaction signatures are zero placeholders except one explicitly invalid synthetic negative case.

A MATCH means **one exact unsigned version-0 System Program native-SOL transfer**, with two static accounts (fee payer and readonly System Program), one writable recipient loaded from one address lookup table, no extra instruction or lookup, interpreted against the supplied fictional snapshot. The snapshot is test input, **not evidence of real chain state**. A cryptographic hash of the transaction bytes does not authenticate the snapshot; identical wire bytes can produce a different result if given a different snapshot. The sample reviewer rejects snapshots with duplicate addresses even if the duplicates are unused, which is intentionally more conservative than general runtime validity.

- `corpus.json`: labeled cases.
- `inputs.json`: same test inputs without decision/rationale/category labels.
- `schema.json`: envelope schema. The runner separately enforces unique IDs and payload interpretation.
- `report.json`: reference benchmark outcomes.
- `sdk-report.json`: independent implementation using pinned Solders plus isolated LiteSVM simulations. These are independent **code paths**, not external reviewer validation.

Reproduce from repo root:

```sh
python -m pip install -r requirements-sdk.txt
python build_v0_fixtures.py
python v0_lookup_bench.py --export-inputs fixtures/v0/inputs.json
python v0_lookup_bench.py --output fixtures/v0/report.json
python verify_v0_sdk.py fixtures/v0/sdk-report.json
```

No keys, live accounts, RPC, network transaction, fees or money. Simulation is solely local; synthetic signature and blockhash checks are disabled only in that isolated VM.
