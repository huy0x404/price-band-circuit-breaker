# Studio deployment — constructor arguments

`__init__(pair: str, band_bps: u256, max_age_sec: u256)`

| Position | Field | Example | Rule |
| --- | --- | --- | --- |
| 0 | `pair` | `"BTC/USD"` | `BTC/USD`, `ETH/USD` or `SOL/USD` |
| 1 | `band_bps` | `50` | integer 1–1000 (0.01%–10%) |
| 2 | `max_age_sec` | `600` | integer 60–86400 |

Empty or zero arguments select the documented defaults (`BTC/USD`, 50 bps, 600 s), so a bare Studio deploy works.

Explicit deployment input:

```json
{"args":["BTC/USD",50,600]}
```

If the dialog asks for raw calldata, paste:

```
DgRhcmdzHTxCVEMvVVNEkQPBJQ==
```

Keep `fee_value`, `salt_nonce`, `user_value` and `valid_until` as they are. After finalization check **GenVM Result: SUCCESS** — `FINALIZED` plus `Accepted` can still mean the validators agreed on an execution error.

## After deployment

1. Call `policy()` and confirm `pair`, `band_bps`, `max_age_sec` and the owner address.
2. Call `attest()` from the owner wallet. With the default 50 bps policy expect `admitted: true`.
3. Deploy a second instance with `{"args":["BTC/USD",1,600]}` and call `attest()`. Expect `reason: "band_exceeded"` whenever the live feeds differ by more than 1 bp (otherwise `admitted: true` — the verdict is always recomputed from the observed prices).
4. Send the deployment and attestation hashes back to record on-chain evidence.
