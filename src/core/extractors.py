"""Parse explicit bounty terms. A reference to a number alone is not a reward."""

import re
from decimal import Decimal

from src.target_issue import has_bounty_label

Reward = tuple[str, str]
UNSPECIFIED = "Not specified"

CURRENCIES = {
    "$": "SigUSD", "usd": "SigUSD", "dollar": "SigUSD", "dollars": "SigUSD",
    "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP",
    "erg": "ERG", "ergo": "ERG", "ergos": "ERG", "sigusd": "SigUSD",
    "rsn": "RSN", "bene": "BENE", "gort": "GORT",
}
NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,5}|[0-9]{1,18})(?:\.[0-9]{1,18})?(?![0-9]|[,.][0-9])"
VALUE = (
    rf"(?:(?P<symbol>[$€£])[ \t]*)?(?P<amount>{NUMBER})"
    r"(?:[ \t]*(?:-[ \t]*)?(?:(?P<currency>sigusd|ergos?|erg|rsn|bene|gort|usd|eur|gbp|dollars?|[$€£])"
    r"|(?P<unit>grams?|g|oz|ounces?)[ \t]+(?:of[ \t]+)?(?P<metal>gold|silver|platinum)))?"
    r"(?!\w)"
)
PREFIX = r"\b(?:bounty(?:\s+(?:of|is))?|amount)\s*(?:[-:]\s*)?"
LABEL = re.compile(r"(?:bounty\s*(?:[-:]\s*)?|b-\s*)" + VALUE + r"(?P<sigusd>\s*\(SigUSD\))?", re.I)
TEXT = re.compile(PREFIX + VALUE, re.I)
SUFFIX = re.compile(r"(?<![\w.,$€£+-])" + VALUE + r"\s+bounty\b", re.I)


def is_bounty_issue(title: str, labels: list[dict]) -> bool:
    """Loose text detection for callers. The directory requires a project label."""
    return "bounty" in title.lower() or title.lower().startswith("b-") or has_bounty_label(labels)


def _reward(match: re.Match) -> Reward | None:
    amount = Decimal(match["amount"].replace(",", ""))
    if amount <= 0:
        return None
    symbol = CURRENCIES.get(match["symbol"])
    if match["metal"]:
        if symbol:
            return None
        unit = "g" if match["unit"].lower().startswith("g") else "oz"
        currency = f'{unit} {match["metal"].upper()}'
    else:
        currency = CURRENCIES.get((match["currency"] or "").lower(), symbol)
        if not currency or (symbol and symbol != currency):
            return None
    value = format(amount, "f")
    return (value.rstrip("0").rstrip(".") if "." in value else value), currency


def label_rewards(labels: list[dict]) -> tuple[Reward, ...]:
    """Deduplicate equivalent labels and retain multiple amounts for the maintainer."""
    rewards = set()
    for label in labels:
        name = label["name"].strip()
        if not has_bounty_label([label]) or not re.search(r"\d", name):
            continue
        match = LABEL.fullmatch(name) or SUFFIX.fullmatch(name)
        if not match or not (reward := _reward(match)):
            return ()  # Never choose a different label when a term cannot be parsed.
        if match.groupdict().get("sigusd") and reward[1] != "SigUSD":
            return ()
        rewards.add(reward)
    return tuple(sorted(rewards, key=lambda item: (item[1], Decimal(item[0]))))


def extract_from_labels(labels: list[dict]) -> tuple[str | None, str | None]:
    rewards = label_rewards(labels)
    return rewards[0] if len(rewards) == 1 else (None, None)


def extract_from_text(title: str, body: str) -> tuple[str | None, str | None]:
    for text in (title, body):
        if not text:
            continue
        rewards = {reward for pattern in (TEXT, SUFFIX) for match in pattern.finditer(text)
                   if (reward := _reward(match))}
        if rewards:
            return rewards.pop() if len(rewards) == 1 else (None, None)
    return None, None


def reward_options(issue: dict) -> tuple[Reward, ...]:
    labels = issue.get("labels", [])
    options = label_rewards(labels)
    # An unrecognised amount label must not let text override the project's terms.
    if options or any(has_bounty_label([label]) and re.search(r"\d", label["name"]) for label in labels):
        return options
    amount, currency = extract_from_text(issue.get("title", ""), issue.get("body", ""))
    return ((amount, currency),) if amount and currency else ()


def extract_bounty_info(issue: dict, fallback_level: str = UNSPECIFIED) -> Reward:
    options = reward_options(issue)
    return options[0] if len(options) == 1 else (fallback_level, fallback_level)
