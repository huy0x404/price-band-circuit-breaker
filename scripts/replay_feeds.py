"""Replay live CoinGecko and Bitstamp BTC/USD responses through Direct Mode."""
from pathlib import Path
import json
import re
import requests
from gltest.direct import VMContext, create_address, deploy_contract

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "price_band_circuit_breaker.py"
COINGECKO = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd&include_last_updated_at=true"
BITSTAMP = "https://www.bitstamp.net/api/v2/ticker/btcusd/"


def get(url):
    response = requests.get(url, timeout=20)
    response.raise_for_status()
    return response.content


cg_body, bs_body = get(COINGECKO), get(BITSTAMP)
cg_doc, bs_doc = json.loads(cg_body), json.loads(bs_body)
cg_price = int(str(cg_doc["bitcoin"]["usd"]).split(".")[0])
bs_price = int(bs_doc["last"].split(".")[0])
dev_bps = (abs(cg_price - bs_price) * 10_000) // max(cg_price, bs_price)
print("live deviation bps:", dev_bps)


def run(band_bps, seed):
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(create_address(seed)):
        c = deploy_contract(CONTRACT, vm, "BTC/USD", band_bps, 600)
        vm.clear_mocks()
        vm.mock_web("^" + re.escape(COINGECKO) + "$", {"status": 200, "body": cg_body})
        vm.mock_web("^" + re.escape(BITSTAMP) + "$", {"status": 200, "body": bs_body})
        receipt = c.attest()
        assert vm.run_validator() is True
        return json.loads(receipt)


first = run(50, "band-replay-owner")
assert first["decision"]["admitted"] is True
assert first["decision"]["reason"] == ""

second = run(1, "band-replay-tight")
expected_reason = "band_exceeded" if dev_bps > 1 else ""
assert second["decision"]["reason"] == expected_reason
assert second["decision"]["admitted"] is (expected_reason == "")

receipts = [first, second]
out = ROOT / "evidence" / "replay_output.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(receipts, indent=2) + "\n", encoding="utf-8")
print(json.dumps(receipts, indent=2))
