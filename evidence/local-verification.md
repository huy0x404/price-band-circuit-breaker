# Local verification — Price Band Circuit Breaker

Date: 1 January 2027. No wallet was used; all checks ran locally in GenLayer Direct Mode.

## Environment

- Python 3.12.10, `genlayer-test==0.30.2`, `genlayer-py==0.19.2`, `cloudpickle==3.1.3`
- `GENVM_VERSION=v0.6.0-rc19`
- Contract source SHA-256: `1915f0fcc1af211a4810afcdbc2638645b1ce499a9b871c22671b0b3288779c5`

## Tests

`python -m pytest -q` → **25 passed, 0 failed**.

Coverage includes:

- admission with integer-scaled prices and exact basis-point deviation;
- auditable negative verdicts `band_exceeded`, `stale_feed`, `nonpositive_price`;
- two-stage validator equivalence: accepts honest tick drift, then recomputes `deviation_bps`, `admitted` and `reason` from the **proposed** prices/timestamps and requires an exact match; includes the exact steward regression (band 50 bps, validator sees 100/99.50, proposal 100/99.40 claiming admitted → rejected);
- rejects large price divergence, stale timestamps, inconsistent deviation, and changed flags, reason, pair or band;
- upstream failures that revert atomically: non-200, invalid JSON, duplicate JSON keys, bad decimal literals, missing price, bad timestamps;
- owner-only attestation and monotone numbered receipts;
- bare, empty and omitted constructor arguments resolving to the documented defaults;
- custom `ETH/USD` pair and rejection of unsupported pairs.

The contract was loaded and executed by GenVM v0.6.0-rc19 during every test; no AST-level restriction was encountered.

## Live replay

`python scripts/replay_feeds.py` fetched live BTC/USD responses from CoinGecko and Bitstamp over HTTPS and replayed them through the same contract and captured validators. Both validators agreed on both runs. Observed feed deviation at replay time: **0 bps** (timestamp skew 38 s). Price values change between runs, so the replay reports the honest live decision rather than forcing a negative outcome; negative `band_exceeded` and `stale_feed` behavior is covered deterministically by the Direct Mode suite above.

1. Policy `BTC/USD`, 50 bps, 600 s: `admitted: true`, `reason: ""`, active receipt published.
2. Policy `BTC/USD`, 1 bps, 600 s: `admitted: true` on this run because the two live feeds happened to agree within 1 bp.

Full output: `evidence/replay_output.json`; machine-readable summary: `verification.json`.

## Studio Dev status

This build has **not** been deployed to Studio Dev because no wallet was available during verification. On-chain transaction hashes should be appended here after deployment under Full Consensus. Constructor arguments are in `DEPLOY.md`.
