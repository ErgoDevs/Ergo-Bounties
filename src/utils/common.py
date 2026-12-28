#!/usr/bin/env python3
"""
Common Utilities Module

This module provides utility functions used throughout the application:
- Directory operations (creating directories)
- Date and time formatting
- String formatting and conversion
- URL generation

These utility functions are designed to be reusable components that help with
common tasks across the application.
"""

import html
import json
import re
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Union, Optional, List

# Configure logging
logger = logging.getLogger(__name__)

# --- Load Constants for Utilities ---
CONSTANTS_PATH = Path(__file__).parent.parent / 'config' / 'constants.json'
CONSTANTS = {}
try:
    with open(CONSTANTS_PATH, 'r', encoding='utf-8') as f:
        CONSTANTS = json.load(f)
    logger.info(f"Loaded constants for utils from {CONSTANTS_PATH}")
except Exception as e:
    logger.warning(f"Could not load constants from {CONSTANTS_PATH} for utils: {e}")

CURRENCY_FILE_NAMES = CONSTANTS.get("currency_file_names", {})
CURRENCY_DISPLAY_NAMES = CONSTANTS.get("currency_display_names", {})
# --- End Load Constants ---


def ensure_directory(directory: Union[str, Path]) -> None:
    """
    Ensure a directory exists, creating it if necessary.

    Args:
        directory: Directory path to create
    """
    try:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        logger.debug(f"Ensured directory exists: {directory}")
    except Exception as e:
        logger.error(f"Error creating directory {directory}: {e}")
        raise


def get_current_timestamp() -> str:
    """
    Get current timestamp in a formatted string.

    Returns:
        Formatted timestamp (YYYY-MM-DD HH:MM:SS)
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def escape_markdown_cell(value: Any) -> str:
    """Escape dynamic text for a GitHub markdown table cell."""
    text = "" if value is None else str(value)
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def escape_markdown_link_text(value: Any) -> str:
    """Escape dynamic text used inside markdown link brackets."""
    text = "" if value is None else str(value)
    return (
        html.escape(text, quote=False).replace("\r", " ")
        .replace("\n", " ")
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )

def format_navigation_badges(
    total_bounties: int,
    languages_count: int,
    currencies_count: int,
    orgs_count: int,
    conversion_rates_count: int,
    relative_path: str = ""
) -> str:
    """
    Format navigation badges for markdown files.

    Args:
        total_bounties: Total number of bounties
        languages_count: Number of languages
        currencies_count: Number of currencies
        orgs_count: Number of organizations
        conversion_rates_count: Number of conversion rates
        relative_path: Relative path for links (e.g., "../" for subdirectories)

    Returns:
        Formatted navigation badges as markdown
    """
    badges = []
    badges.append(f"[![All Bounties](https://img.shields.io/badge/All%20Bounties-{total_bounties}-blue)]({relative_path}all.md)")
    badges.append(f"[![By Language](https://img.shields.io/badge/By%20Language-{languages_count}-green)]({relative_path}summary.md#languages)")
    badges.append(f"[![By Currency](https://img.shields.io/badge/By%20Currency-{currencies_count}-yellow)]({relative_path}summary.md#currencies)")
    badges.append(f"[![By Organization](https://img.shields.io/badge/By%20Organization-{orgs_count}-orange)]({relative_path}summary.md#projects)")
    badges.append(f"[![Unassigned](https://img.shields.io/badge/Unassigned-Check%20first-teal)]({relative_path}unassigned.md)")
    badges.append(f"[![New](https://img.shields.io/badge/New-Recent-blueviolet)]({relative_path}new-bounties.md)")
    badges.append(f"[![Active](https://img.shields.io/badge/Recently%20Active-Updated-success)]({relative_path}recently-active.md)")
    badges.append(f"[![Starter](https://img.shields.io/badge/Starter-Friendly-brightgreen)]({relative_path}starter-bounties.md)")
    badges.append(f"[![Stale](https://img.shields.io/badge/Stale-180d%2B-lightgrey)]({relative_path}stale-bounties.md)")


    return " ".join(badges)

def add_footer_buttons(relative_path: str = "") -> str:
    """
    Add standard footer buttons to markdown files.

    Args:
        relative_path: Relative path for links (e.g., "../" for subdirectories)

    Returns:
        HTML code for footer buttons
    """
    return f"""

---

<div align="center">
  <p>
    <a href="{relative_path}../docs/donate.md"><img src="https://img.shields.io/badge/❤️%20Donate-F44336" alt="Donate"></a>
    <a href="{relative_path}../docs/bounty-submission-guide.md"><img src="https://img.shields.io/badge/🔒%20How%20To%20Claim-4CAF50" alt="Claim a Bounty"></a>
  </p>
</div>
"""

# Renamed from format_currency_filename and consolidated logic from config.py
def get_currency_filename(currency: str) -> str:
    """
    Get the filename to use for a currency, using constants if available.

    Args:
        currency: Currency name or code

    Returns:
        Normalized filename for the currency
    """
    # Use loaded constants map first
    if currency in CURRENCY_FILE_NAMES:
        return CURRENCY_FILE_NAMES[currency]
    # Fallback logic (same as before, but now centralized)
    elif currency == "Not specified":
        return "not_specified"
    # Handle both 'g GOLD' and 'gGOLD' consistently if needed
    elif currency == "g GOLD" or currency == "gGOLD":
        return "gold"
    else:
        # Default to lowercase if no specific rule
        return currency.lower().replace(" ", "-")

# New function, logic moved from config.py
def get_currency_display_name(currency: str) -> str:
    """
    Get the display name for a currency, using constants if available.

    Args:
        currency: Currency code

    Returns:
        Formatted display name for the currency, or the original code if not found.
    """
    # Use loaded constants map
    return CURRENCY_DISPLAY_NAMES.get(currency, currency)


def format_currency_link(currency: str, directory: str = "by_currency", prefix: str = "") -> str:
    """
    Format a currency name as a link to its dedicated page.

    Args:
        currency: Currency name or code
        directory: Directory containing currency files

    Returns:
        Markdown link to the currency page
    """
    filename = get_currency_filename(currency) # Use the consolidated function
    display_name = get_currency_display_name(currency) # Use the new display name function
    return f"[{display_name}]({prefix}{directory}/{filename}.md)"

def format_organization_link(org: str, directory: str = "by_org", prefix: str = "") -> str:
    """
    Format an organization name as a link to its dedicated page.

    Args:
        org: Organization name
        directory: Directory containing organization files

    Returns:
        Markdown link to the organization page
    """
    return f"[{org}]({prefix}{directory}/{org.lower()}.md)"

def get_language_filename(language: str) -> str:
    """Use the same portable, fragment-free slug for pages and their links."""
    name = language.lower().replace("#", "-sharp").replace("+", "-plus")
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "unknown"


def format_language_link(language: str, directory: str = "by_language", prefix: str = "") -> str:
    """
    Format a language name as a link to its dedicated page.

    Args:
        language: Programming language name
        directory: Directory containing language files

    Returns:
        Markdown link to the language page
    """
    return f"[{language}]({prefix}{directory}/{get_language_filename(language)}.md)"

def wrap_with_guardrails(content: str, header: str = "") -> str:
    """
    Wrap content with guardrails for protection against automatic updates.

    Args:
        content: Markdown content
        header: Optional header to include before the content

    Returns:
        Content wrapped with guardrails
    """
    timestamp = get_current_timestamp()

    guardrails = f"""<!-- GENERATED FILE - DO NOT EDIT DIRECTLY -->
<!-- Generated on: {timestamp} -->

{header}

{content}

<!-- END OF GENERATED CONTENT -->
"""
    return guardrails
