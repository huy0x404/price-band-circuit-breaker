from pathlib import Path
import json
import re
import pytest
from gltest.direct import VMContext, create_address, deploy_contract

SRC = Path(__file__).resolve().parents[1] / "contracts" / "price_band_circuit_breaker.py"
OWNER = create_address("band-owner")
OTHER = create_address("band-other")
DEFAULT_PRICE = "45290.50"
STAMP_PRICE = "45280.25"
TS = 1797948666


def dump(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


def fixture(price=DEFAULT_PRICE, stamp=STAMP_PRICE, ts=TS, stamp_ts=TS + 30, coin="bitcoin"):
    cg = {coin: {"usd": float(price), "last_updated_at": ts}}
    cg_raw = ('{"' + coin + '":{"usd":' + price + ',"last_updated_at":' + str(ts) + '}}').encode()
    bs = {"last": stamp, "timestamp": str(stamp_ts), "volume": "123.45", "bid": "45270.00"}
    return cg_raw, bs


def urls(coin="bitcoin", pair="btcusd"):
    return (
        f"https://api.coingecko.com/api/v3/simple/price?ids={coin}&vs_currencies=usd&include_last_updated_at=true",
        f"https://www.bitstamp.net/api/v2/ticker/{pair}/",
    )


def feed(vm, cg_raw, bs, coin="bitcoin", pair="btcusd", cg_status=200):
    vm.clear_mocks()
    cg_url, bs_url = urls(coin, pair)
    vm.mock_web("^" + re.escape(cg_url) + "$", {"status": cg_status, "body": cg_raw})
    vm.mock_web("^" + re.escape(bs_url) + "$", {"status": 200, "body": dump(bs)})


@pytest.fixture
def node():
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        yield vm, deploy_contract(SRC, vm, "BTC/USD", 50, 600)


def test_happy_path_admits_and_validator_agrees(node):
    vm, c = node
    feed(vm, *fixture())
    first = c.attest()
    decision = json.loads(first)["decision"]
    assert decision["admitted"] is True and decision["reason"] == ""
    assert decision["sources"]["coingecko"]["price"] == 45290500000
    assert decision["sources"]["bitstamp"]["price"] == 45280250000
    assert decision["deviation_bps"] == 2
    assert c.current() == first and c.attestation(1) == first
    assert vm.run_validator() is True


def test_band_exceeded_is_auditable(node):
    vm, c = node
    feed(vm, *fixture(price="46000.00", stamp="45000.00"))
    decision = json.loads(c.attest())["decision"]
    assert decision["admitted"] is False and decision["reason"] == "band_exceeded"
    assert decision["deviation_bps"] > 50
    assert c.current() == ""
    assert vm.run_validator() is True


def test_stale_feed_is_auditable(node):
    vm, c = node
    feed(vm, *fixture(stamp_ts=TS + 5000))
    decision = json.loads(c.attest())["decision"]
    assert decision["admitted"] is False and decision["reason"] == "stale_feed"
    assert c.current() == ""
    assert vm.run_validator() is True


def test_validator_tolerates_small_tick_drift(node):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest())["decision"]
    # Validator sees prices that moved by less than 10 bps.
    feed(vm, *fixture(price="45310.00", stamp="45290.00", ts=TS + 5, stamp_ts=TS + 35))
    assert vm.run_validator(leader_result=dump(first)) is True


@pytest.mark.parametrize("mutation", [
    ("admitted", False),
    ("reason", "band_exceeded"),
    ("pair", "ETH/USD"),
    ("band_bps", 100),
    ("deviation_bps", 999),
])
def test_validator_rejects_material_changes(node, mutation):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest())["decision"]
    bad = json.loads(dump(first))
    bad[mutation[0]] = mutation[1]
    assert vm.run_validator(leader_result=dump(bad)) is False


def test_validator_rejects_large_price_divergence(node):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest())["decision"]
    feed(vm, *fixture(price="47000.00", stamp="45000.00"))
    assert vm.run_validator(leader_result=dump(first)) is False


def test_validator_rejects_inconsistent_deviation(node):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest())["decision"]
    bad = json.loads(dump(first))
    bad["deviation_bps"] = 100
    assert vm.run_validator(leader_result=dump(bad)) is False


def test_validator_recomputes_admission_from_proposed_prices(node):
    # Exact steward scenario: band 50 bps, validator sees 100/99.50 (50 bps,
    # admitted). A proposal of 100/99.40 (60 bps) is within the 10 bps tick
    # tolerance but its own prices breach the band, so it must be rejected.
    vm, c = node
    feed(vm, *fixture(price="100.00", stamp="99.50"))
    c.attest()
    bad = {
        "pair": "BTC/USD",
        "band_bps": 50,
        "max_age_sec": 600,
        "sources": {
            "coingecko": {"price": 100_000_000, "timestamp": TS},
            "bitstamp": {"price": 99_400_000, "timestamp": TS + 30},
        },
        "deviation_bps": 60,
        "admitted": True,
        "reason": "",
    }
    assert vm.run_validator(leader_result=dump(bad)) is False
    bad["admitted"] = False
    bad["reason"] = "band_exceeded"
    assert vm.run_validator(leader_result=dump(bad)) is True


def test_validator_recomputes_reason_from_proposed_timestamps(node):
    vm, c = node
    # Both leader and validator observe a stale 900 s timestamp skew.
    feed(vm, *fixture(stamp_ts=TS + 900))
    c.attest()
    bad = json.loads(dump(json.loads(c.attestation(1))["decision"]))
    bad["admitted"] = True
    bad["reason"] = ""
    assert vm.run_validator(leader_result=dump(bad)) is False
    bad["admitted"] = False
    bad["reason"] = "stale_feed"
    assert vm.run_validator(leader_result=dump(bad)) is True


def test_validator_rejects_stale_timestamps(node):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest())["decision"]
    feed(vm, *fixture(ts=TS + 4000, stamp_ts=TS + 4030))
    assert vm.run_validator(leader_result=dump(first)) is False


@pytest.mark.parametrize("bad", ["cg_500", "bad_json", "duplicate_key", "bad_decimal", "missing_price", "bad_timestamp"])
def test_bad_feed_reverts_without_receipt(node, bad):
    vm, c = node
    cg_raw, bs = fixture()
    cg_url = urls()[0]
    if bad == "bad_json":
        cg_raw = b"{nope"
    if bad == "duplicate_key":
        cg_raw = cg_raw[:-1] + b',"bitcoin":{"usd":1}}'
    if bad == "bad_decimal":
        cg_raw = b'{"bitcoin":{"usd":"not-a-number","last_updated_at":1797948666}}'
    if bad == "missing_price":
        cg_raw = b'{"bitcoin":{"last_updated_at":1797948666}}'
    if bad == "bad_timestamp":
        bs["timestamp"] = "yesterday"
    feed(vm, cg_raw, bs, cg_status=500 if bad == "cg_500" else 200)
    with vm.expect_revert():
        c.attest()
    assert c.current() == "" and c.attestation(1) == ""


def test_nonpositive_price_is_auditable(node):
    vm, c = node
    cg_raw, bs = fixture()
    bs["last"] = "0"
    feed(vm, cg_raw, bs)
    decision = json.loads(c.attest())["decision"]
    assert decision["admitted"] is False and decision["reason"] == "nonpositive_price"
    assert c.current() == ""
    assert vm.run_validator() is True


def test_owner_only_and_monotonic_receipts(node):
    vm, c = node
    with vm.prank(OTHER), vm.expect_revert("Only the owner"):
        c.attest()
    feed(vm, *fixture())
    first = c.attest()
    second = c.attest()
    assert first != second and json.loads(second)["number"] == 2
    assert c.current() == second and c.attestation(1) == first


def test_empty_deploy_args_use_default_policy():
    vm = VMContext()
    vm.check_pickling = True
    owner = create_address("band-default-owner")
    with vm.activate(), vm.prank(owner):
        c = deploy_contract(SRC, vm, "", "", "")
        policy = json.loads(c.policy())
        assert policy["pair"] == "BTC/USD" and policy["band_bps"] == 50 and policy["max_age_sec"] == 600
        feed(vm, *fixture())
        assert json.loads(c.attest())["decision"]["admitted"] is True


def test_no_deploy_args_use_default_policy():
    vm = VMContext()
    vm.check_pickling = True
    owner = create_address("band-noargs-owner")
    with vm.activate(), vm.prank(owner):
        c = deploy_contract(SRC, vm)
        feed(vm, *fixture())
        assert json.loads(c.attest())["decision"]["admitted"] is True


def test_custom_eth_pair_and_unsupported_pair():
    vm = VMContext()
    vm.check_pickling = True
    owner = create_address("band-eth-owner")
    with vm.activate(), vm.prank(owner):
        c = deploy_contract(SRC, vm, "ETH/USD", 100, 600)
        feed(vm, *fixture(coin="ethereum"), coin="ethereum", pair="ethusd")
        decision = json.loads(c.attest())["decision"]
        assert decision["admitted"] is True and decision["pair"] == "ETH/USD"
        assert vm.run_validator() is True
    with vm.expect_revert("Unsupported pair"), vm.prank(owner):
        deploy_contract(SRC, vm, "DOGE/USD", 50, 600)
