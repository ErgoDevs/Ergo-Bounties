#!/usr/bin/env python3
"""Read-only diagnostic for GitHub and the same quotes the directory consumes."""

import logging
from pathlib import Path
import sys

import requests

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.api.currency_client import CurrencyClient, SOURCES, erg_per_unit


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        response = requests.get("https://api.github.com/repos/ErgoDevs/Ergo-Bounties", timeout=10)
        response.raise_for_status()
        if response.json().get("full_name", "").lower() != "ergodevs/ergo-bounties":
            raise ValueError("Wrong repository")
    except (requests.RequestException, AttributeError, ValueError) as exc:
        logging.error("GitHub API check failed (%s)", exc)
        return 1
    logging.info("GitHub repository metadata retrieved")
    client = CurrencyClient()
    rates = client.get_all_rates()
    for name in SOURCES:
        if name in rates:
            logging.info("%s %.6f ERG at %s", name, erg_per_unit(name, rates), client.quotes[name].updated)
        else:
            logging.error("No usable %s quote", name)
    return 0 if rates.keys() == SOURCES.keys() else 1


if __name__ == "__main__":
    raise SystemExit(main())
