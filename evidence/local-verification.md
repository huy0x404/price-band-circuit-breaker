# Local verification — Price Band Circuit Breaker

Date: 22 December 2026. No wallet was used; all checks ran locally in GenLayer Direct Mode.

## Environment

- Python 3.12.10, `genlayer-test==0.30.2`, `genlayer-py==0.19.2`, `cloudpickle==3.1.3`
- `GENVM_VERSION=v0.6.0-rc19`
- Contract source SHA-256: `42e152a7cf781b7149e14ca3e66f431504ea780898815020724fb86f25c7a03b`

## Tests

`python -m pytest -q` → **23 passed, 0 failed**.

Coverage includes:

- admission with integer-scaled prices and exact basis-point deviation;
- auditable negative verdicts `band_exceeded`, `stale_feed`, `nonpositive_price`;
- tolerance-based validator equivalence: accepts honest tick drift, rejects large price divergence, stale timestamps, inconsistent deviation, and changed flags, reason, pair or band;
- upstream failures that revert atomically: non-200, invalid JSON, duplicate JSON keys, bad decimal literals, missing price, bad timestamps;
- owner-only attestation and monotone numbered receipts;
- bare, empty and omitted constructor arguments resolving to the documented defaults;
- custom `ETH/USD` pair and rejection of unsupported pairs.

The contract was loaded and executed by GenVM v0.6.0-rc19 during every test; no AST-level restriction was encountered.

## Live replay

`python scripts/replay_feeds.py` fetched live BTC/USD responses from CoinGecko and Bitstamp over HTTPS and replayed them through the same contract and captured validators. Both validators agreed on both runs. Observed feed deviation: **15 bps**.

1. Policy `BTC/USD`, 50 bps, 600 s: `admitted: true`, `reason: ""`, active receipt published.
2. Policy `BTC/USD`, 1 bps, 600 s: `admitted: false`, `reason: "band_exceeded"` — the same real data trips the tighter circuit breaker.

Full output: `evidence/replay_output.json`; machine-readable summary: `verification.json`.

## Studio Dev status

This build has **not** been deployed to Studio Dev because no wallet was available during verification. On-chain transaction hashes should be appended here after deployment under Full Consensus. Constructor arguments are in `DEPLOY.md`.
