# IntentBench for Solana — prototype

**An offline, reproducible evaluation dataset for Solana AI-agent payment-intent reviewers.** This is not a wallet, signer, trading bot, audit, runtime policy firewall, or claim of production-grade safety.

## Problem

Solana developers can use simulation to assess runtime outcomes, but a valid transaction can still disagree with a user's intended payment. A shared, labeled regression corpus lets teams compare intent reviewers without keys, wallets, API credits, or sending transactions. The initial profile is deliberately narrow: exactly one unsigned legacy System Program native-SOL transfer with an explicitly provided source, destination and integer lamport amount. Everything outside that profile needs review.

### How this differs from existing work

- [Solana Bench](https://solana.com/news/solana-bench) measures transaction-building competence; this prototype measures a narrow transaction's **intent agreement** and conservative rejection behavior. It should complement, not duplicate, that effort.
- [Solana conformance](https://github.com/zachsplat/solana-conformance) tests decoding correctness across wire formats. IntentBench adds explicit synthetic human intent and manually specified expected review results.
- [Existing agent firewall](https://github.com/winsznx/solana-agent-firewall) and [IntentProof](https://github.com/FeeeeelixWong/intent-proof) are examples of actual pre-sign safeguards. This is a possible shared independent regression dataset for such projects rather than another wallet firewall. No integrations, endorsement, novel-first claim or users are asserted.

## Run now

Python 3.10+, standard library only. No setup keys, dependencies, funds, network calls, or account data.

```sh
python -m unittest discover -s tests -v
python intentbench.py --output report.json
python intentbench.py --export-inputs fixtures/inputs.json
```

The 24 manually labeled synthetic cases cover 4 exact-payment controls, 20 cases requiring review (wrong amount/destination/source, extra/unknown instructions, unexpected signer, unsupported format, bad serialized data). The sample reviewer matched all 24, excluded 20 out-of-scope cases, and missed none of the four controls. The intentionally inadequate always-MATCH baseline catches only 4/24 and the always-REVIEW baseline misses all four valid controls. **This self-authored small corpus is a smoke test, not an independent external audit or proof of real-world effectiveness.**

To test your own reviewer, feed it the unlabeled cases in `fixtures/inputs.json` and create a JSON file mapping case IDs to objects containing `"decision": "MATCH"` or `"decision": "REVIEW"`. Then run:

```sh
python intentbench.py --predictions candidate.json --output report.json
```

Exit status is nonzero if labels don't match. Report tracks false accepts, missed controls and missing responses. The reference parser uses base64 wire bytes, canonical compact lengths, header account permissions, program ID, instruction data and integer lamports. The sample public keys and blockhashes are generated from fixed fictional labels and are **not live accounts or usable recent blockhashes**. No connection or transaction broadcast is implemented.

## Versioned fixture contract and continuous integration

The v0.1.1 [fixture envelope schema](fixtures/schema.json) and runner reject empty corpora, duplicate case IDs, malformed dataset metadata and duplicate JSON properties. This preserves deliberately invalid transaction payloads as benchmark cases, while preventing malformed benchmark inputs from silently passing. The 24 published cases and labels are unchanged. CI regenerates the corpus, checks the exported inputs and baseline report byte-for-byte, and runs the independent local SDK/VM tests. No wallets or RPC services are used.

## SDK and in-memory VM validation

Optional verification uses the Rust-backed Python SDK [Solders](https://kevinheavey.github.io/solders/) pinned to version 0.27.1.

```sh
python -m pip install -r requirements-sdk.txt
python verify_sdk.py sdk-report.json
```

Result: all 4 positive controls underwent local simulation and the exact recipient credit matched the intended amount; actual local account state did not change. SDK sanitization passed 20 and canonical byte roundtrip matched 21 of 24 fixtures. The wrong-recipient/source and wrong-amount examples are syntactically valid transactions but independently decode to an intent mismatch. The SDK is not being treated as a complete policy engine. Signature and blockhash checks are disabled **only in the isolated in-memory simulation of explicitly synthetic unsigned fixtures**.

## See the difference: runtime success is not intent agreement

Run the local comparison after installing the optional SDK dependency:

```sh
python compare_runtime_and_intent.py comparison-report.json
```

| Synthetic case | LiteSVM simulation | IntentBench |
| --- | --- | --- |
| Exact payment (100,000 lamports) | SUCCESS | MATCH |
| Different recipient (100,000 lamports) | SUCCESS | REVIEW |
| Amount too high (100,001 lamports) | SUCCESS | REVIEW |
| Amount too low (99,999 lamports) | SUCCESS | REVIEW |

All four transactions simulated successfully with synthetic in-memory balances, and account state remained unchanged. The three mismatches were correctly flagged by the narrow intent reviewer. See [comparison-report.json](./comparison-report.json) for exact results. No real keys, funds or network are involved; signature and blockhash checks are disabled only for the synthetic local tests.

The [Solana Foundation's announcement of Solana Bench](https://solana.com/news/solana-bench) invites further open-source benchmark research. IntentBench studies a complementary question: whether an otherwise valid payment matches the explicitly agreed destination and amount. This is a proposed contribution, not an accepted grant or independent endorsement.

## Experimental v0 address-lookup profile

The separate [v0 synthetic ALT dataset](fixtures/v0/README.md) adds 34 manually specified fixtures (7 MATCH, 27 REVIEW). It does not change the 24 legacy cases or their scores. The profile is restricted to a single unsigned version-0 System Program payment with one writable recipient loaded from an explicitly supplied synthetic lookup-table snapshot. No live table authenticity, activation, finality or blockhash validity is asserted.

```sh
python v0_lookup_bench.py --output fixtures/v0/report.json
python v0_lookup_bench.py --export-inputs fixtures/v0/inputs.json
python -m pip install -r requirements-sdk.txt
python build_v0_fixtures.py
python verify_v0_sdk.py fixtures/v0/sdk-report.json
```

The reference and independent SDK-based implementation matched all 34 labels, for 58 fixtures across both profiles. Six positive controls and five REVIEW cases simulated successfully in the isolated local VM; in particular, unchanged transaction bytes can credit a different recipient when given a different supplied lookup-table snapshot. Each simulation checked actual receiver credit and confirmed local state was unchanged. The uint64-maximum case is byte-level intent agreement only, not a simulated or funded transfer. Additional cases cover index 128, distinct counterparties, noncanonical key/amount strings, payer aliases, reversed instruction account order, trailing bytes and extra lookups. These tests are not an external security audit and do not authorize real payments. See [Solana's lookup-table documentation](https://solana.com/developers/cookbook/transactions/lookup-tables).

## Known limits

Do not use the prototype to authorize real transfers. The original legacy profile does not support versioned transactions or ALTs; the separate experimental v0 profile below supports only a single synthetic lookup recipient. Neither profile supports SPL tokens, Token-2022, nonzero signatures, compute/priority fees, CPI, actual account state, fee checks, blockhash validity, on-chain simulation, signing or execution. MATCH means only that the bytes agree with the narrow synthetic case's intent. It does not mean a payment is safe.

The self-authored fixture labels are not an independent security audit. A separate SDK-based codec and in-memory VM check now validates the initial four MATCH controls, with independent amount and destination decoding, and verifies that simulation leaves the local state unchanged. More profiles need independent review. Do not submit secret keys or private transaction data.

## Public-good development roadmap (proposed, not completed)

1. **Independent verification:** four positive controls already checked using Solders and LiteSVM; expand independently reviewed fixtures and add reproducible CI. Publish the corpus/schema and reference baseline under MIT.
2. **Coverage:** independently reviewed v0/v1 and address-table fixtures; add token/mint/authority semantics in explicitly documented profiles; fail closed for unsupported operations; publish report methodology and versioned data.
3. **Integration and feedback:** add a stable JSON adapter and CI examples for two willing independent Solana agent tool maintainers; seek real feedback before asserting adoption. Package developer docs and a public demo that uses no keys or spends money.

Technical sources: [Solana transaction structure](https://solana.com/developers/docs/core/transactions/transaction-structure), [instruction structure](https://solana.com/developers/docs/core/instructions/instruction-structure), [LiteSVM](https://solana.com/developers/docs/tools/litesvm), [Solana's agent developer guide](https://solana.com/developers/docs/tools/ai).

AI-assisted open-source exploratory prototype maintained by Hitesh Suthar. Not independently audited or funded. MIT license.
