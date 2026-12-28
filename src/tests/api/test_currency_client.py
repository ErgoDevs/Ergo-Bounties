from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import requests

from src.api.currency_client import CurrencyClient, EXPLORERS, SOURCES, erg_per_unit


def test_calculate_erg_value_uses_supported_conversion_modes():
    client = CurrencyClient()
    rates = {"SigUSD": 2.0, "GORT": 4.0, "RSN": 8.0, "BENE": 5.0, "gGOLD": 10.0}

    assert client.calculate_erg_value("12", "ERG", rates) == 12.0
    assert client.calculate_erg_value("10", "SigUSD", rates) == 5.0
    assert client.calculate_erg_value("8", "GORT", rates) == 2.0
    assert client.calculate_erg_value("16", "RSN", rates) == 2.0
    assert client.calculate_erg_value("15", "BENE", rates) == 3.0
    assert client.calculate_erg_value("3", "g GOLD", rates) == 30.0


def test_calculate_erg_value_returns_zero_for_unknown_or_non_amounts():
    client = CurrencyClient()

    assert client.calculate_erg_value("Not specified", "ERG", {}) == 0.0
    assert client.calculate_erg_value("Ongoing", "ERG", {}) == 0.0
    assert client.calculate_erg_value("10", "UNKNOWN", {}) == 0.0
    assert client.calculate_erg_value("abc", "ERG", {}) == 0.0


def records(currency, updated):
    source = SOURCES[currency]
    box = {
        "transactionId": "a" * 64, "boxId": "b" * 64, "mainChain": True,
        "spentTransactionId": None, "value": 10_000_000_000,
        "assets": [{"tokenId": source.nft, "amount": 1}],
    }
    if source.token:
        decimals = {"SigUSD": 2, "RSN": 3, "GORT": 0}[currency]
        box["assets"] += [
            {"tokenId": "c" * 64, "amount": 500},
            {"tokenId": source.token, "amount": 20 * 10**decimals, "decimals": decimals},
        ]
    else:
        raw = "752517475923431" if currency == "gGOLD" else "6480000000"
        box["additionalRegisters"] = {"R4": {"sigmaType": "SLong", "renderedValue": raw}}
    tx = {"id": box["transactionId"], "outputs": [{"boxId": box["boxId"]}],
          "timestamp": int(updated.timestamp() * 1000)}
    return {"items": [box], "total": 1}, tx


NOW = datetime(2026, 12, 28, 14, tzinfo=timezone.utc)


@pytest.mark.parametrize("currency,erg", [
    ("SigUSD", 0.5), ("RSN", 0.5), ("GORT", 0.5),
    ("gGOLD", 752.517475923431), ("BENE", 6.48),
])
def test_read_quote_units_and_source(currency, erg):
    client = CurrencyClient()
    data, tx = records(currency, NOW)
    client._json = Mock(side_effect=[data, tx])
    quote = client._read_quote(EXPLORERS[0], currency, NOW)
    assert quote.updated == NOW
    assert quote.url == f"{EXPLORERS[0]}/transactions/{tx['id']}"
    assert erg_per_unit(currency, {currency: quote.rate}) == pytest.approx(erg)
    client._json.assert_any_call(f"{EXPLORERS[0]}/boxes/unspent/byTokenId/{SOURCES[currency].nft}")


@pytest.mark.parametrize("currency,age", [
    ("gGOLD", timedelta(hours=24, seconds=1)), ("BENE", timedelta(days=2)),
    ("SigUSD", timedelta(days=7, seconds=1)), ("GORT", timedelta(minutes=-6)),
])
def test_reject_stale_or_future_quotes(currency, age):
    client = CurrencyClient()
    client._json = Mock(side_effect=records(currency, NOW - age))
    with pytest.raises(ValueError, match="Stale"):
        client._read_quote(EXPLORERS[0], currency, NOW)


@pytest.mark.parametrize("change", [
    lambda box: box["assets"][0].update(tokenId="fake"),
    lambda box: box["assets"][0].update(amount=2),
    lambda box: box["assets"][2].update(tokenId="fake"),
    lambda box: box["assets"][2].update(decimals=0),
    lambda box: box["assets"][2].update(amount=0),
    lambda box: box.update(value=-100),
    lambda box: box.update(spentTransactionId="spent"),
    lambda box: box.update(mainChain=False),
    lambda box: box.update(transactionId="../malformed"),
    lambda box: box.update(boxId="d" * 64),
])
def test_wrong_or_unverified_pool_is_never_quoted(change):
    client = CurrencyClient()
    data, tx = records("RSN", NOW)
    change(data["items"][0])
    client._json = Mock(side_effect=[data, tx])
    with pytest.raises(ValueError):
        client._read_quote(EXPLORERS[0], "RSN", NOW)


@pytest.mark.parametrize("field,invalid", [
    ("sigmaType", "SInt"), ("renderedValue", "1.2"), ("renderedValue", "0"),
    ("renderedValue", str(2**63)),
])
def test_malformed_register_is_never_quoted(field, invalid):
    client = CurrencyClient()
    data, tx = records("gGOLD", NOW)
    data["items"][0]["additionalRegisters"]["R4"][field] = invalid
    client._json = Mock(side_effect=[data, tx])
    with pytest.raises(ValueError):
        client._read_quote(EXPLORERS[0], "gGOLD", NOW)


def test_failover_is_per_asset_and_outages_clear_previous_rates():
    client = CurrencyClient()
    data, tx = records("RSN", datetime.now(timezone.utc))

    def explorer(url):
        if url.startswith(EXPLORERS[0]):
            raise requests.Timeout()
        if url.endswith(SOURCES["RSN"].nft):
            return data
        if url.endswith(tx["id"]):
            return tx
        return {"items": [], "total": 0}

    client._json = explorer
    assert client.get_all_rates() == {"RSN": 2.0}
    assert client.quotes["RSN"].url.startswith(EXPLORERS[1])
    assert client.calculate_erg_value("20", "RSN") == 10
    client._json = Mock(side_effect=ValueError("Invalid JSON"))
    assert client.get_all_rates() == {}
    assert client.quotes == {}
    assert client.calculate_erg_value("20", "RSN") == 0
    assert client.calculate_erg_value("10", "ERG") == 10


@pytest.mark.parametrize("amount", ["NaN", "inf", "-12", "0", None])
def test_invalid_amounts_are_excluded(amount):
    assert CurrencyClient().calculate_erg_value(amount, "ERG") == 0
