"""Price ERG rewards from identifiable, dated public Ergo boxes.

For compatibility with existing callers, rates are units per ERG, except
gGOLD which is ERG per gram. erg_per_unit is the only conversion boundary.
"""

import logging
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from requests import RequestException

from src.api.base_client import BaseClient

logger = logging.getLogger(__name__)

EXPLORERS = ("https://api.ergoplatform.com/api/v1", "https://api.ergoscan.me/api/v1")
NANO_ERG = 10**9


@dataclass(frozen=True)
class Source:
    nft: str
    name: str
    token: str = ""
    decimals: int = 0


# Only use the specified ERG/token pools. Symbols alone are not unique.
SOURCES = {
    "SigUSD": Source(
        "9916d75132593c8b07fe18bd8d583bda1652eed7565cf41a4738ddd90fc992ec",
        "ERG/SigUSD pool",
        "03faf2cb329f2e90d6d23b58d91bbb6c046aa143261cc21f52fbe2824bfcbf04", 2,
    ),
    "GORT": Source(
        "d1c9e20657b4e37de3cd279a994266db34b18e6e786371832ad014fd46583198",
        "ERG/GORT pool",
        "7ba2a85fdb302a181578b1f64cb4a533d89b3f8de4159efece75da41041537f9",
    ),
    "RSN": Source(
        "cadac6db847a715e3577d8f2fbb2edfb2280f20924abf51bf83704a9ddc511b2",
        "ERG/RSN pool",
        "8b08cdd5449a9592a9e79711d7d79249d7a03c535d17efaee83e216e80a44c4b", 3,
    ),
    "BENE": Source(
        "011d3364de07e5a26f0c4eef0852cddb387039a921b7154ef3cab22c6eda887f",
        "ERG/USD oracle ($1 estimate)",
    ),
    "gGOLD": Source(
        "3c45f29a5165b030fdb5eaf5d81f8108f9d8f507b31487dd51f4ae08fe07cf4a",
        "Gold oracle",
    ),
}


@dataclass(frozen=True)
class Quote:
    rate: float
    updated: datetime
    url: str


def rate_key(currency: str) -> str:
    return "gGOLD" if currency == "g GOLD" else currency


def erg_per_unit(currency: str, rates: dict[str, float]) -> float | None:
    if currency == "ERG":
        return 1.0
    key = rate_key(currency)
    rate = rates.get(key)
    if type(rate) not in (int, float) or rate <= 0 or not math.isfinite(rate):
        return None
    return rate if key == "gGOLD" else 1 / rate


def erg_value(amount: str, currency: str, rates: dict[str, float]) -> float:
    """Only positive, convertible rewards contribute to estimates and rankings."""
    rate = erg_per_unit(currency, rates)
    if rate is None:
        return 0.0
    try:
        value = float(amount) * rate
    except (ValueError, TypeError, OverflowError):
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0


def _positive(value) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Invalid reserve or register amount")
    return value


def _box_rate(currency: str, box: dict) -> float:
    source = SOURCES[currency]
    assets = box["assets"]
    if (box["mainChain"] is not True or box.get("spentTransactionId") or
            assets[0]["tokenId"] != source.nft or _positive(assets[0]["amount"]) != 1):
        raise ValueError("Unexpected or spent pool box")
    if source.token:
        if (len(assets) != 3 or assets[2]["tokenId"] != source.token
                or assets[2]["decimals"] != source.decimals):
            raise ValueError("Wrong asset or decimals in ERG pool")
        tokens = _positive(assets[2]["amount"]) / 10**source.decimals
        return tokens / (_positive(box["value"]) / NANO_ERG)

    register = box["additionalRegisters"]["R4"]
    if register["sigmaType"] != "SLong" or not re.fullmatch("[0-9]{1,19}", register["renderedValue"]):
        raise ValueError("Invalid oracle datapoint")
    raw = _positive(int(register["renderedValue"]))
    if currency == "gGOLD":
        # oracle-core's nanoerg_kgau is nanoERG per kilogram, not grams per ERG.
        return raw / NANO_ERG / 1000
    return NANO_ERG / raw  # USD per ERG, using the directory's one-dollar BENE assumption.


class CurrencyClient(BaseClient):
    def __init__(self, timeout: int = 10):
        super().__init__(timeout=timeout)
        self.rates: dict[str, float] = {}
        self.quotes: dict[str, Quote] = {}

    def _json(self, url: str) -> dict:
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Expected an explorer object")
        return result

    def _read_quote(self, api: str, currency: str, now: datetime) -> Quote:
        source = SOURCES[currency]
        data = self._json(f"{api}/boxes/unspent/byTokenId/{source.nft}")
        if data["total"] != 1 or len(data["items"]) != 1:
            raise ValueError("Expected one current pool box")
        box = data["items"][0]
        rate = _box_rate(currency, box)
        tx_id = box["transactionId"]
        if not re.fullmatch("[a-f0-9]{64}", tx_id) or not re.fullmatch("[a-f0-9]{64}", box["boxId"]):
            raise ValueError("Invalid box or transaction ID")
        url = f"{api}/transactions/{tx_id}"
        tx = self._json(url)
        if tx["id"] != tx_id or not any(output["boxId"] == box["boxId"] for output in tx["outputs"]):
            raise ValueError("Transaction does not contain the quoted box")
        updated = datetime.fromtimestamp(_positive(tx["timestamp"]) / 1000, timezone.utc)
        max_age = timedelta(days=7 if source.token else 1)
        if not -timedelta(minutes=5) <= now - updated <= max_age:
            raise ValueError("Stale or future-dated quote")
        return Quote(rate, updated, url)

    def get_all_rates(self) -> dict[str, float]:
        """Use a second explorer on failure. Never price an outage with a fixed constant."""
        self.quotes = {}
        now = datetime.now(timezone.utc)
        for currency in SOURCES:
            for api in EXPLORERS:
                try:
                    self.quotes[currency] = self._read_quote(api, currency, now)
                    break
                except (RequestException, KeyError, ValueError, TypeError, IndexError, OverflowError, OSError) as exc:
                    logger.warning("No usable %s rate from %s (%s)", currency, api, exc)
        self.rates = {currency: quote.rate for currency, quote in self.quotes.items()}
        return self.rates

    def calculate_erg_value(self, amount: str, currency: str, rates: dict[str, float] | None = None) -> float:
        """Unquoted rewards stay in the directory and contribute nothing to ERG sums."""
        return erg_value(amount, currency, self.rates if rates is None else rates)
