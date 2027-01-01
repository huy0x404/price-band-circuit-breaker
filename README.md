# Price Band Circuit Breaker

A standalone GenLayer Intelligent Contract that admits a market-price attestation only when **two independent exchanges/data feeds agree within an owner-set basis-point band**, then records an auditable circuit-breaker decision for downstream risk parameters.

## Why this exists

A single price feed can be stale, manipulated, or siloed. Risk systems need a primitive that says "these two independent sources agreed within tolerance at this consensus round" — and can prove disagreement when they do not. Unlike exact-match oracles, this contract uses **tolerance-based validator equivalence**, so normal price ticks between validators do not break consensus while material divergence or manipulation does.

## GenLayer consensus

At deployment the owner fixes one of three supported pairs (`BTC/USD`, `ETH/USD`, `SOL/USD`), a band in basis points (1–1000), and a feed freshness window in seconds (60–86400). `attest()` queries CoinGecko's spot endpoint and Bitstamp's ticker endpoint. Both responses are bounded at 64 KB, parsed with duplicate-key rejection, and turned into **integer** prices scaled by 1e6 (no floating-point arithmetic in consensus) plus 10-digit Unix timestamps. Relative deviation is integer division in basis points.

A verdict is `admitted` only when both prices are positive, `deviation_bps <= band_bps`, and the two feed timestamps are within `max_age_sec`. Otherwise the first reason — `band_exceeded`, `stale_feed`, or `nonpositive_price` — is recorded as an auditable negative verdict. Network failure, malformed JSON, duplicate keys, bad decimals, or bad timestamps revert atomically with no receipt.

Validators independently query both feeds in a **two-stage equivalence check**. First, the proposed raw prices must be within 10 bps of the validator's own observation and the timestamps within the freshness window, so honest ticks between validators do not break consensus. Second — and crucially — **every policy-dependent field (`deviation_bps`, `admitted`, `reason`) is recomputed from the proposed prices, timestamps and policy** by the same `derive()` function the leader uses, and must match the proposal exactly. A proposal cannot hide a band breach inside the tick tolerance: if its own prices exceed the configured band, the recomputed verdict is `band_exceeded` and the proposal is rejected.

## State and calls

| Call | Result |
| --- | --- |
| `policy()` | Immutable owner, pair, band and freshness window |
| `attest()` | Owner-only; records a complete price-agreement verdict |
| `current()` | Latest admitted receipt, or empty string |
| `attestation(number)` | An exact historic receipt, or empty string |

Admission is separate from activation: a `band_exceeded` observation is recorded without overwriting the active attestation. Audit numbers advance on every successful observation.

## Verdict shape

```json
{
  "pair": "BTC/USD",
  "band_bps": 50,
  "max_age_sec": 600,
  "sources": {
    "coingecko": {"price": 45327000000, "timestamp": 1797948893},
    "bitstamp": {"price": 45398360000, "timestamp": 1797948970}
  },
  "deviation_bps": 15,
  "admitted": true,
  "reason": ""
}
```

Prices are integers scaled by 1e6 (e.g. `45327000000` = 45327.000000 USD).

## Scope and bounds

This is a price-agreement circuit breaker, **not** a general-purpose price oracle, a trading signal, or an investment tool. It reads two specific public endpoints without API keys and does not authenticate their operators. Only the three fixed pairs, 64 KB responses, 12+6 decimal digits, 10-digit Unix timestamps, and 1–1000 bps bands are supported. A price movement during a consensus round can cause a rollback; the contract prefers safety over liveness.

Empty or omitted constructor arguments select the documented example policy (`BTC/USD`, 50 bps, 600 s), so a bare Studio deploy works. Explicit values are strictly validated.

## Reproduce (no wallet required)

```
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:GENVM_VERSION="v0.6.0-rc19"; .\.venv\Scripts\python.exe -m pytest -q
$env:GENVM_VERSION="v0.6.0-rc19"; .\.venv\Scripts\python.exe scripts/replay_feeds.py
```

On macOS/Linux use `python3.12 -m venv .venv`, `source .venv/bin/activate` and normal shell exports.

The replay downloads live BTC/USD responses from both feeds, verifies consensus on a 50 bps policy and a 1 bps policy on the same real snapshot, and reports the honest live verdict (which may be admitted when the feeds agree closely). `band_exceeded` and `stale_feed` are covered deterministically in the Direct Mode suite. Output is saved to `evidence/replay_output.json`.

## Layout

- `contracts/price_band_circuit_breaker.py` — the Intelligent Contract
- `tests/test_gate.py` — Direct Mode suite (23 tests)
- `scripts/replay_feeds.py` — live two-feed replay with no wallet
- `evidence/` — local verification and replay output
- `verification.json` — machine-readable verification record
- `DEPLOY.md` — Studio constructor arguments

[CoinGecko API](https://docs.coingecko.com/reference/simple-price) · [Bitstamp API](https://www.bitstamp.net/api/) · [GenLayer Direct Mode](https://docs.genlayer.com/api-references/genlayer-test/direct)
