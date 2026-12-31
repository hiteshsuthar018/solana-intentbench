# Fixture format v0.1

`corpus.json`: array of cases containing unique id, category, human-reviewed expected label (currently author-labeled), why, explicit intent and unsigned_tx_base64. `inputs.json` excludes expected, why and category for candidate adapters. Addresses are 32-byte lowercase hex, amount is a canonical positive decimal integer string in lamports, no floating point, maximum u64. Fixture transactions are synthetic unsigned legacy transactions (some intentionally malformed or unsupported), not valid for real-world submission. MATCH means only exact agreement with the documented single transfer intent profile, REVIEW means requiring manual review or unsupported/invalid format. Never interpret MATCH as a wallet authorization. Freeze case meanings in any versioned release.

## v0.1.1 envelope contract

The machine-readable [schema](schema.json) describes fixture structure, not valid on-chain transactions. Intent and transaction strings are deliberately permitted to contain invalid payloads so negative fixtures remain testable. The standard-library runner additionally rejects duplicate case IDs, duplicate JSON object properties, unknown prediction IDs and empty corpora. Schema checks are not security reviews of candidate transactions. The published 24 fixture IDs and labels are unchanged.
