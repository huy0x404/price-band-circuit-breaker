# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }
"""Two-feed price agreement circuit breaker with tolerance-based equivalence."""
import json
import re
import genlayer as gl
from genlayer import Address, u256
from genlayer.storage import TreeMap

MAX_BODY = 65_536
SCALE = 1_000_000
PAIR = r"[A-Z]{3,10}/[A-Z]{3,10}"
DECIMAL = r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?"
FIELDS = ["pair", "band_bps", "max_age_sec", "sources", "deviation_bps", "admitted", "reason"]
SOURCE_FIELDS = ["price", "timestamp"]
FEEDS = {
    "BTC/USD": ("bitcoin", "btcusd"),
    "ETH/USD": ("ethereum", "ethusd"),
    "SOL/USD": ("solana", "solusd"),
}
DEFAULT_PAIR = "BTC/USD"
DEFAULT_BAND_BPS = 50
DEFAULT_MAX_AGE = 600
TOLERANCE_BPS = 10


def dump(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


def read_json(url: str) -> tuple:
    result = gl.nondet.web.get(url)
    data = result.body
    if result.status != 200 or not isinstance(data, bytes) or len(data) > MAX_BODY:
        raise ValueError("Feed unavailable, non-200, or oversized")
    doc = json.loads(data, object_pairs_hook=unique)
    if not isinstance(doc, dict):
        raise ValueError("Invalid feed response")
    return doc, data


def parse_decimal(text) -> int:
    if not isinstance(text, str) or not re.fullmatch(DECIMAL, text):
        raise ValueError("Malformed decimal price")
    parts = text.split(".")
    whole = int(parts[0])
    frac = int((parts[1] + "000000")[:6]) if len(parts) > 1 else 0
    return whole * SCALE + frac


def parse_timestamp(value) -> int:
    text = value if type(value) is str else (str(value) if type(value) is int else "")
    if not re.fullmatch(r"[0-9]{10}", text):
        raise ValueError("Malformed feed timestamp")
    stamp = int(text)
    if not 1_000_000_000 <= stamp <= 9_999_999_999:
        raise ValueError("Malformed feed timestamp")
    return stamp


def coingecko_observation(doc, raw: bytes, coin_id: str):
    entry = doc.get(coin_id)
    if not isinstance(entry, dict):
        raise ValueError("Missing CoinGecko currency entry")
    match = re.search(r'"usd"\s*:\s*(' + DECIMAL + r')', raw.decode("utf-8"))
    if match is None:
        raise ValueError("Missing CoinGecko price literal")
    return {"price": parse_decimal(match[1]), "timestamp": parse_timestamp(entry.get("last_updated_at"))}


def bitstamp_observation(doc):
    return {"price": parse_decimal(doc.get("last")), "timestamp": parse_timestamp(doc.get("timestamp"))}


def deviation_bps(a: int, b: int) -> int:
    high = a if a >= b else b
    if high == 0:
        return 0
    return (abs(a - b) * 10_000) // high


def derive(p1: int, p2: int, t1: int, t2: int, band_bps: int, max_age_sec: int) -> tuple:
    # Single source of truth for every policy-dependent verdict field.
    dev = deviation_bps(p1, p2)
    reasons = []
    if p1 <= 0 or p2 <= 0:
        reasons.append("nonpositive_price")
    if dev > band_bps:
        reasons.append("band_exceeded")
    if abs(t1 - t2) > max_age_sec:
        reasons.append("stale_feed")
    return dev, len(reasons) == 0, (reasons[0] if reasons else "")


def observe(pair: str, band_bps: int, max_age_sec: int) -> str:
    coin_id, stamp_pair = FEEDS[pair]
    g_doc, g_raw = read_json(f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd&include_last_updated_at=true")
    b_doc, _ = read_json(f"https://www.bitstamp.net/api/v2/ticker/{stamp_pair}/")
    sources = {
        "coingecko": coingecko_observation(g_doc, g_raw, coin_id),
        "bitstamp": bitstamp_observation(b_doc),
    }
    p1, p2 = sources["coingecko"]["price"], sources["bitstamp"]["price"]
    t1, t2 = sources["coingecko"]["timestamp"], sources["bitstamp"]["timestamp"]
    dev, admitted, reason = derive(p1, p2, t1, t2, band_bps, max_age_sec)
    return dump({
        "pair": pair,
        "band_bps": band_bps,
        "max_age_sec": max_age_sec,
        "sources": sources,
        "deviation_bps": dev,
        "admitted": admitted,
        "reason": reason,
    })


def close(a: int, b: int, tolerance_bps: int) -> bool:
    if a == b:
        return True
    high = a if a >= b else b
    return high > 0 and (abs(a - b) * 10_000) // high <= tolerance_bps


def equivalent(expected: str, proposed: str) -> bool:
    # Two-stage check. First, the proposed raw observations must be close
    # enough to this validator's independent observation to accept honest
    # ticks. Second, EVERY derived field (deviation, admission, reason) is
    # recomputed from the PROPOSED prices, timestamps and policy, and must
    # match the proposal exactly. Tolerance never relaxes the admission rule.
    try:
        own, prop = json.loads(expected), json.loads(proposed)
    except Exception:
        return False
    if not isinstance(own, dict) or not isinstance(prop, dict):
        return False
    if sorted(own.keys()) != sorted(FIELDS) or sorted(prop.keys()) != sorted(FIELDS):
        return False
    for key in ["pair", "band_bps", "max_age_sec"]:
        if own[key] != prop[key]:
            return False
    os_, ps_ = own["sources"], prop["sources"]
    if not isinstance(os_, dict) or not isinstance(ps_, dict):
        return False
    if sorted(os_.keys()) != ["bitstamp", "coingecko"] or sorted(ps_.keys()) != sorted(os_.keys()):
        return False
    for name in os_:
        x, y = os_[name], ps_[name]
        if not isinstance(x, dict) or not isinstance(y, dict):
            return False
        if sorted(x.keys()) != sorted(SOURCE_FIELDS) or sorted(y.keys()) != sorted(SOURCE_FIELDS):
            return False
        if type(x["price"]) is not int or type(x["timestamp"]) is not int:
            return False
        if type(y["price"]) is not int or type(y["timestamp"]) is not int:
            return False
        if not close(x["price"], y["price"], TOLERANCE_BPS):
            return False
        if abs(x["timestamp"] - y["timestamp"]) > own["max_age_sec"]:
            return False
    p1, p2 = ps_["coingecko"]["price"], ps_["bitstamp"]["price"]
    t1, t2 = ps_["coingecko"]["timestamp"], ps_["bitstamp"]["timestamp"]
    dev, admitted, reason = derive(p1, p2, t1, t2, own["band_bps"], own["max_age_sec"])
    return prop["deviation_bps"] == dev and prop["admitted"] == admitted and prop["reason"] == reason


class PriceBandCircuitBreaker(gl.contract.Contract):
    owner: Address
    pair: str
    band_bps: u256
    max_age_sec: u256
    active_receipt: str
    attempts: u256
    attestations: TreeMap[u256, str]

    def __init__(self, pair: str = DEFAULT_PAIR, band_bps: u256 = DEFAULT_BAND_BPS, max_age_sec: u256 = DEFAULT_MAX_AGE):
        # Empty/blank/zero arguments select the documented example policy.
        if pair == "":
            pair = DEFAULT_PAIR
        band = DEFAULT_BAND_BPS if band_bps == "" or int(band_bps) == 0 else int(band_bps)
        age = DEFAULT_MAX_AGE if max_age_sec == "" or int(max_age_sec) == 0 else int(max_age_sec)
        if not re.fullmatch(PAIR, pair) or pair not in FEEDS:
            raise ValueError("Unsupported pair; use BTC/USD, ETH/USD or SOL/USD")
        if not 1 <= band <= 1000:
            raise ValueError("Band must be between 1 and 1000 basis points")
        if not 60 <= age <= 86_400:
            raise ValueError("Freshness window must be between 60 and 86400 seconds")
        self.owner = gl.message.sender_address
        self.pair = pair
        self.band_bps = u256(band)
        self.max_age_sec = u256(age)
        self.active_receipt = ""
        self.attempts = u256(0)

    @gl.public.view
    def policy(self) -> str:
        return dump({"pair": self.pair, "band_bps": int(self.band_bps), "max_age_sec": int(self.max_age_sec), "owner": str(self.owner)})

    @gl.public.view
    def current(self) -> str:
        return self.active_receipt

    @gl.public.view
    def attestation(self, number: u256) -> str:
        return self.attestations.get(number, "")

    @gl.public.write
    def attest(self) -> str:
        if gl.message.sender_address != self.owner:
            raise ValueError("Only the owner may attest a price band")
        pair = self.pair
        band = int(self.band_bps)
        age = int(self.max_age_sec)

        def observe_fn():
            return observe(pair, band, age)

        def validate(proposed: gl.vm.Result) -> bool:
            if not isinstance(proposed, gl.vm.Return) or type(proposed.calldata) is not str:
                return False
            try:
                return equivalent(observe_fn(), proposed.calldata)
            except Exception:
                return False

        result = json.loads(gl.vm.run_nondet(observe_fn, validate))
        number = u256(int(self.attempts) + 1)
        receipt = dump({"number": int(number), "decision": result})
        self.attestations[number] = receipt
        self.attempts = number
        if result["admitted"]:
            self.active_receipt = receipt
        return receipt
