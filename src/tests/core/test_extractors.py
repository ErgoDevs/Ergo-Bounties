import pytest

from src.core.extractors import (
    extract_bounty_info, extract_from_labels, extract_from_text, is_bounty_issue, reward_options,
)


def test_detects_bounty_from_title_and_labels():
    assert is_bounty_issue("Bounty: implement parser", []) is True
    assert is_bounty_issue("Implement parser", [{"name": "b-100-erg"}]) is True
    assert is_bounty_issue("Implement parser", [{"name": "bug"}]) is False


def test_extracts_currency_amount_from_labels():
    assert extract_from_labels([{"name": "bounty-100erg"}]) == ("100", "ERG")
    assert extract_from_labels([{"name": "b-50sigusd"}]) == ("50", "SigUSD")


def test_extracts_precious_metal_amount_from_labels():
    assert extract_from_labels([{"name": "bounty-2g gold"}]) == ("2", "g GOLD")


def test_extracts_currency_amount_from_text():
    assert extract_from_text("Fix wallet", "Bounty: 1,000 SigUSD") == ("1000", "SigUSD")
    assert extract_from_text("50 ERG bounty", "") == ("50", "ERG")


def test_extracts_no_amount_fallback():
    issue = {
        "title": "Bounty without amount",
        "body": "Needs work",
        "labels": [{"name": "bounty"}],
    }

    assert extract_bounty_info(issue) == ("Not specified", "Not specified")


@pytest.mark.parametrize("name,expected", [
    ("Bounty 300$ (SigUSD)", ("300", "SigUSD")),
    ("Bounty: 2g of gold", ("2", "g GOLD")),
    ("Bounty - 0.125 ERG", ("0.125", "ERG")),
    ("1,000 ERG bounty", ("1000", "ERG")),
    ("200 RSN Bounty", ("200", "RSN")),
    ("B-€20.00", ("20", "EUR")),
    ("Bounty £5", ("5", "GBP")),
    ("Bounty 01.0050 BENE", ("1.005", "BENE")),
    ("B-50-GORT", ("50", "GORT")),
])
def test_explicit_label_amounts(name, expected):
    assert extract_from_labels([{"name": name}]) == expected


@pytest.mark.parametrize("name", [
    "Bounty: 100 ADA", "Bounty 2 ETH", "Bounty 500", "Bounty 0 ERG",
    "Bounty 12,34 ERG", "Bounty $12 ERG", "Bounty 10 ERG (SigUSD)",
    "Bounty 10 ERG or 20 SigUSD", "Bounty 20-50 ERG", "Bounty 20.15.5 ERG",
])
def test_unknown_or_ambiguous_label_never_silently_replaced_by_text(name):
    issue = {"title": "Bounty: 500 ERG", "labels": [{"name": name}]}
    assert reward_options(issue) == ()


def test_conflicts_are_deterministic_and_aliases_collapse():
    labels = [{"name": "Bounty: 500 SigUSD"}, {"name": "Bounty 50$"}, {"name": "B-50.00 USD"}]
    for order in (labels, labels[::-1]):
        issue = {"title": "Bounty: 50 ERG", "labels": order}
        assert reward_options(issue) == (("50", "SigUSD"), ("500", "SigUSD"))
        assert extract_bounty_info(issue) == ("Not specified", "Not specified")
    assert reward_options({"labels": labels[1:]}) == (("50", "SigUSD"),)


def test_text_requires_currency_and_explicit_bounty_context():
    assert extract_from_text("Bounty: 0.125 ERG", "") == ("0.125", "ERG")
    assert extract_from_text("Bounty: 2g of gold", "") == ("2", "g GOLD")
    assert extract_from_text("Bounty €50", "") == ("50", "EUR")
    assert extract_from_text("1,000 ERG bounty", "") == ("1000", "ERG")
    assert extract_from_text("Cost 10 ERG", "Bounty: 10 ADA") == (None, None)
    assert extract_from_text("", "Bounty: 10 ERG. Bounty: 30 ERG.") == (None, None)
