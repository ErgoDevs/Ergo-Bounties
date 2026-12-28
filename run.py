#!/usr/bin/env python3
"""Run the same local scan used by the directory workflow."""

import argparse
import logging
import os
from pathlib import Path

from src.bounty_finder import main


def main_with_args():
    parser = argparse.ArgumentParser(description="Refresh the Ergo bounty directory")
    parser.add_argument("--refresh", action="store_true",
                        help="Accepted for compatibility. Local runs always refresh.")
    parser.add_argument("--verbose", action="store_true", help="Enable detailed scan logging")
    args = parser.parse_args()
    if args.verbose:
        logging.getLogger("src").setLevel(logging.DEBUG)

    # BountyConfig handles both environment tokens and the supported dotenv paths.
    os.chdir(Path(__file__).resolve().parent)
    main()


if __name__ == "__main__":
    main_with_args()
