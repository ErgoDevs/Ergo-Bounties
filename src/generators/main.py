#!/usr/bin/env python3
"""
Output Generators Module

This module contains functions for generating various markdown output files:
- Language-specific files
- Organization-specific files
- Currency-specific files
- Summary files
- Featured bounties
- High-value bounties
- Price tables

Each generator function follows a similar pattern: it takes input data, processes it,
formats markdown content, and writes output files.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List, Any
from pathlib import Path
from decimal import Decimal

# Import from sibling modules and parent packages
from ..utils.common import (
    ensure_directory,
    get_current_timestamp,
    get_currency_filename,
    get_language_filename,
    get_currency_display_name,
    escape_markdown_link_text,
)
from ..utils.markdown import (
    generate_navigation_section,
    # generate_filter_section, # Not used currently
    generate_standard_bounty_table,
    upstream_status,
    target_issue_url,
    wrap_with_guardrails,
    update_readme_badges,  # Re-exported by src.generators.
    add_footer_buttons,
    format_currency_link,
    format_organization_link,
    format_language_link
)
from ..api.currency_client import SOURCES, Quote, erg_per_unit, erg_value
from ..target_issue import has_linked_work, no_referenced_work

# Configure logging
logger = logging.getLogger(__name__)

def group_by_language(bounty_data: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Group bounties by language.

    Args:
        bounty_data: List of bounty data dictionaries

    Returns:
        Dictionary of language -> list of bounties
    """
    languages = {}
    for bounty in bounty_data:
        primary_lang = bounty["primary_lang"]
        if primary_lang not in languages:
            languages[primary_lang] = []
        languages[primary_lang].append(bounty)

    return languages


def group_by_organization(bounty_data: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Group bounties by organization.

    Args:
        bounty_data: List of bounty data dictionaries

    Returns:
        Dictionary of organization -> list of bounties
    """
    orgs = {}
    for bounty in bounty_data:
        owner = bounty["owner"]
        org_key = next((key for key in orgs if key.lower() == owner.lower()), owner)
        if org_key not in orgs:
            orgs[org_key] = []
        orgs[org_key].append(bounty)
    return orgs


def group_by_currency(bounty_data: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Group bounties by currency.

    Args:
        bounty_data: List of bounty data dictionaries

    Returns:
        Dictionary of currency -> list of bounties
    """
    currencies_dict = {}
    for bounty in bounty_data:
        currency = bounty["currency"]

        if currency not in currencies_dict:
            currencies_dict[currency] = []
        currencies_dict[currency].append(bounty)
    return currencies_dict


def calculate_currency_totals(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float]
) -> Dict[str, Dict[str, Any]]:
    """
    Calculate totals by currency.

    Args:
        bounty_data: List of bounty data dictionaries
        conversion_rates: Dictionary of currency conversion rates

    Returns:
        Dictionary of currency -> {count, value} totals
    """
    totals = {}
    for currency, rows in group_by_currency(bounty_data).items():
        amounts = [b["amount"] for b in rows if b["amount"] not in ("Not specified", "Ongoing")]
        values = [erg_value(amount, currency, conversion_rates) for amount in amounts]
        totals[currency] = {
            "count": len(rows),
            "native": sum(map(Decimal, amounts)) if amounts else None,
            "value": sum(values),
            "priced": sum(value > 0 for value in values),
        }
    return totals


def find_high_value_bounties(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    threshold: float = 1000.0
) -> List[Dict[str, Any]]:
    """Rank only priced rewards strictly over the displayed ERG threshold."""
    results = []
    for bounty in bounty_data:
        value = erg_value(bounty["amount"], bounty["currency"], conversion_rates)
        if value > max(threshold, 0):
            results.append({**bounty, "value": value})
    return sorted(results, key=lambda row: row["value"], reverse=True)


def find_featured_bounties(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    count: int = 2
) -> List[Dict[str, Any]]:
    return find_high_value_bounties(bounty_data, conversion_rates, threshold=0)[:count]


def find_beginner_friendly_bounties(bounty_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Find bounties that are tagged as beginner-friendly.

    Args:
        bounty_data: List of bounty data dictionaries

    Returns:
        List of beginner-friendly bounty objects
    """
    beginner_tags = [
        'beginner', 'beginner-friendly', 'good-first-issue',
        'good first issue', 'easy', 'starter', 'newbie'
    ]

    beginner_bounties = []

    for bounty in bounty_data:
        labels = [label.lower() for label in bounty.get("labels", [])]

        if any(tag in label for tag in beginner_tags for label in labels):
            beginner_bounties.append(bounty)

    return beginner_bounties


# --- Generator Functions ---

def _clear_markdown_dir(directory: Path) -> None:
    """Remove old generated markdown pages before writing current category pages."""
    ensure_directory(directory)
    for path in directory.glob("*.md"):
        try:
            path.unlink()
        except OSError as e:
            logger.error(f"Error removing stale generated file {path}: {e}")
            raise

def _generate_markdown_page(
    filename: str,
    title: str,
    page_bounties: List[Dict[str, Any]],
    all_bounty_data: List[Dict[str, Any]], # Needed for global counts
    conversion_rates: Dict[str, float],
    total_bounties: int, # Overall total
    nav_relative_path: str = "../",
    extra_content: str = "", # For things like currency rate display
    # Add flags to control table columns
    show_org: bool = True,
    show_language: bool = True,
    sort_by: str = "value"
) -> None:
    """
    Helper function to generate a standard markdown bounty page.

    Args:
        filename: The output markdown file path.
        title: The H1 title for the page.
        page_bounties: List of bounties specific to this page.
        all_bounty_data: Full list of all bounties (for calculating global counts).
        conversion_rates: Dictionary of conversion rates.
        total_bounties: Total number of bounties across all categories.
        nav_relative_path: Relative path for navigation links.
        extra_content: Optional extra markdown content to insert before the main table.
    """
    logger.debug(f"Generating page: {filename}")

    # Calculate necessary counts for navigation
    languages = group_by_language(all_bounty_data)
    currencies_dict = group_by_currency(all_bounty_data)
    orgs = group_by_organization(all_bounty_data)
    currencies_count = len(currencies_dict)
    orgs_count = len(orgs)
    languages_count = len(languages)

    values = [erg_value(b["amount"], b["currency"], conversion_rates) for b in page_bounties]
    priced = sum(value > 0 for value in values)
    page_bounty_count = len(page_bounties)

    # Build content
    content = ""
    content += f"*Report generated: {get_current_timestamp()} UTC*\n\n"
    # Add stats badges for the specific page
    content += f"![Total Bounties: {page_bounty_count}](https://img.shields.io/badge/Total%20Bounties-{page_bounty_count}-blue)"
    if priced:
        content += (f" · [Estimated value]({nav_relative_path}currency_prices.md) "
                    f"**{sum(values):,.2f} ERG** across {priced} of {page_bounty_count} issues")
    content += "\n\n"

    # Add navigation badges (using global counts)
    content += generate_navigation_section(
        total_bounties,
        languages_count,
        currencies_count,
        orgs_count,
        len(conversion_rates),
        nav_relative_path
    )

    # Add any extra content provided
    if extra_content:
        content += extra_content + "\n\n"

    # Add the main bounty table for the page, passing the flags
    content += f"## {title.lstrip('# ')}\n\n" # Use title for H2 heading
    content += generate_standard_bounty_table(
        page_bounties,
        conversion_rates,
        show_org=show_org,
        show_language=show_language,
        sort_by=sort_by,
        link_prefix=nav_relative_path
    )

    # Add footer buttons
    content += add_footer_buttons(nav_relative_path)

    # Wrap with guardrails
    final_content = wrap_with_guardrails(content, title) # Use wrap_with_guardrails

    # Write to file
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(final_content)
        logger.debug(f"Successfully wrote {filename}")
    except Exception as e:
        logger.error(f"Error writing file {filename}: {e}")
        raise


def generate_language_files(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str
) -> None:
    """
    Generate language-specific markdown files.

    Args:
        bounty_data: List of bounty data
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        bounties_dir: Bounties directory
    """
    languages = group_by_language(bounty_data)
    language_dir = Path(bounties_dir) / 'by_language'
    _clear_markdown_dir(language_dir)

    logger.info(f"Generating language-specific files for {len(languages)} languages")

    for language, language_bounties in languages.items():
        language_file = language_dir / f'{get_language_filename(language)}.md'
        page_title = f"# {language} Bounties"

        _generate_markdown_page(
            filename=str(language_file),
            title=page_title,
            page_bounties=language_bounties,
            all_bounty_data=bounty_data,
            conversion_rates=conversion_rates,
            total_bounties=total_bounties,
            nav_relative_path="../",
            show_language=False # Don't show language column on language page
        )
    logger.info(f"Generated {len(languages)} language-specific files")


def generate_organization_files(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str
) -> None:
    """
    Generate organization-specific markdown files.

    Args:
        bounty_data: List of bounty data
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        bounties_dir: Bounties directory
    """
    orgs = group_by_organization(bounty_data)
    org_dir = Path(bounties_dir) / 'by_org'
    _clear_markdown_dir(org_dir)

    logger.info(f"Generating organization-specific files for {len(orgs)} organizations")

    for org, org_bounties in orgs.items():
        org_file = org_dir / f'{org.lower()}.md'
        page_title = f"# {org} Bounties"

        _generate_markdown_page(
            filename=str(org_file),
            title=page_title,
            page_bounties=org_bounties,
            all_bounty_data=bounty_data,
            conversion_rates=conversion_rates,
            total_bounties=total_bounties,
            nav_relative_path="../",
            show_org=False # Don't show org column on org page
        )
    logger.info(f"Generated {len(orgs)} organization-specific files")


def generate_currency_files(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str
) -> None:
    directory = Path(bounties_dir) / "by_currency"
    _clear_markdown_dir(directory)
    for currency, rows in group_by_currency(bounty_data).items():
        rate = erg_per_unit(currency, conversion_rates)
        name = get_currency_display_name(currency)
        if currency == "Not specified":
            title = "# Confirm the reward with the project"
            note = "These issues have missing terms or multiple reward labels. They are excluded from ERG estimates."
        else:
            title = f"# {name} Bounties"
            note = (f"One unit is approximately {rate:,.6f} ERG." if rate is not None
                    else "No current ERG estimate. These rewards are excluded from ERG totals.")
            note += " [Rates and sources](../currency_prices.md)"
        _generate_markdown_page(
            str(directory / f"{get_currency_filename(currency)}.md"), title, rows,
            bounty_data, conversion_rates, total_bounties, extra_content=note,
        )


def generate_price_table(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str,
    quotes: dict[str, Quote] | None = None,
) -> None:
    """Publish the specific source and age of each quote used by this scan."""
    groups = group_by_currency(bounty_data)
    listed_files = {get_currency_filename(key) for key in groups}
    content = generate_navigation_section(
        total_bounties, len(group_by_language(bounty_data)), len(groups),
        len(group_by_organization(bounty_data)), len(conversion_rates)
    )
    content += (
        "## Conversion estimates\n\n"
        "Rates are indicative. Confirm the actual reward on the target issue. "
        "Each source links to the transaction that created the quoted box.\n\n"
        "| Unit | ERG per unit | Source | Updated (UTC) |\n"
        "|---|---:|---|---|\n"
    )
    for currency, source in SOURCES.items():
        name = (format_currency_link(currency) if get_currency_filename(currency) in listed_files
                else get_currency_display_name(currency))
        quote = (quotes or {}).get(currency)
        rate = erg_per_unit(currency, conversion_rates)
        if quote and rate is not None:
            content += f"| {name} | {rate:,.6f} | [{source.name}]({quote.url}) | {quote.updated:%Y-%m-%d %H:%M} |\n"
        else:
            content += f"| {name} | Unavailable | {source.name} | — |\n"
    content += (
        "\nPool estimates use reserve ratios before fees and slippage. The pool must have "
        "updated within seven days. Oracle data expires after 24 hours. "
        "BENE uses an assumed US dollar per token. Gold is quoted per gram.\n\n"
        "Issues without one clear amount or a current quote stay listed and are excluded "
        "from ERG totals and rankings. [Check coverage](status.md) · "
        "[How rates are calculated](../docs/how-it-works.md#conversion-estimates)\n"
    )
    (Path(bounties_dir) / "currency_prices.md").write_text(
        wrap_with_guardrails(content + add_footer_buttons(), "# Currency prices"), encoding="utf-8"
    )


def generate_high_value_bounties_file(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str,
    high_value_threshold: float = 1000.0
) -> None:
    """
    Generate a high-value bounties markdown file. (Reverted - Not using helper)

    Args:
        bounty_data: List of bounty data
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        bounties_dir: Bounties directory
        high_value_threshold: Minimum ERG value to be considered high-value
    """
    languages = group_by_language(bounty_data)
    currencies_dict = group_by_currency(bounty_data)
    orgs = group_by_organization(bounty_data)
    currencies_count = len(currencies_dict)

    logger.info(f"Generating high-value bounties file (threshold: {high_value_threshold} ERG)")

    # Find high-value bounties using the module-level function
    high_value_bounties = find_high_value_bounties(bounty_data, conversion_rates, threshold=high_value_threshold)

    high_value_file = Path(bounties_dir) / 'high-value-bounties.md' # Use Path
    page_title = f"# High-Value Bounties (Over {high_value_threshold:,.0f} ERG)"

    # Build content manually
    content = ""
    content += f"*Report generated: {get_current_timestamp()} UTC*\n\n"
    content += f"Total high-value bounties: **{len(high_value_bounties)}**\n\n"
    content += generate_navigation_section(
        total_bounties,
        len(languages),
        currencies_count,
        len(orgs),
        len(conversion_rates),
        "" # Relative path from data/
    )
    content += "Ranked by [estimated value](currency_prices.md). Confirm terms on the target issue.\n\n"
    # Custom table for high-value bounties
    content += "| Bounty | Organization | Estimate | Reward | Primary Language | Target issue |\n"
    content += "|--------|--------------|-------|----------|------------------|--------|\n"
    for bounty in high_value_bounties:
        owner = bounty["owner"]
        title = escape_markdown_link_text(bounty["title"])
        url = target_issue_url(bounty)
        currency = bounty["currency"]
        primary_lang = bounty["primary_lang"]
        erg_value = bounty["value"]
        org_link = format_organization_link(owner)
        primary_lang_link = format_language_link(primary_lang)
        currency_link = format_currency_link(currency)
        content += f"| [{title}]({url}) | {org_link} | {erg_value:,.2f} ERG | {bounty['amount']} {currency_link} | {primary_lang_link} | {upstream_status(bounty)} |\n"

    content += add_footer_buttons()

    final_content = wrap_with_guardrails(content, page_title)
    try:
        # Cast Path to string for open()
        with open(str(high_value_file), 'w', encoding='utf-8') as f:
            f.write(final_content)
        logger.info(f"Generated high-value bounties file with {len(high_value_bounties)} bounties")
    except Exception as e:
        logger.error(f"Error writing file {high_value_file}: {e}")
        raise


def generate_main_file(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str
) -> None:
    """
    Generate the main markdown file with all bounties. (Reverted - Not using helper)

    Args:
        bounty_data: List of bounty data
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        bounties_dir: Bounties directory
    """
    languages = group_by_language(bounty_data)
    currencies_dict = group_by_currency(bounty_data)
    orgs = group_by_organization(bounty_data)
    currencies_count = len(currencies_dict)

    logger.info("Generating main bounty file")

    md_file = Path(bounties_dir) / 'all.md' # Use Path
    page_title = "# All Open Bounties"

    # Build content manually
    content = ""
    content += f"*Report generated: {get_current_timestamp()} UTC*\n\n"
    content += generate_navigation_section(
        total_bounties,
        len(languages),
        currencies_count,
        len(orgs),
        len(conversion_rates),
        "" # Relative path from data/
    )

    content += ("[Ask to claim on the target issue](/docs/bounty-submission-guide.md). "
                "The project maintainer decides who takes the work and whether it qualifies for payment. "
                "A merged PR can be a partial fix. [Check these references](possibly-resolved.md) before starting.\n\n"
                "[Unassigned issues](unassigned.md) · "
                "[Proposals awaiting a bounty label](proposals.md) · "
                "[Reward estimates and exclusions](status.md#conversion-estimates)\n\n")

    content += "## All Bounties\n\n"
    # Main page shows all columns (defaults are True)
    content += generate_standard_bounty_table(bounty_data, conversion_rates)
    content += add_footer_buttons()

    final_content = wrap_with_guardrails(content, page_title)
    try:
        # Cast Path to string for open()
        with open(str(md_file), 'w', encoding='utf-8') as f:
            f.write(final_content)
        logger.info("Generated main bounty file")
    except Exception as e:
        logger.error(f"Error writing file {md_file}: {e}")
        raise


def generate_bounty_discovery_files(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    bounties_dir: str
) -> None:
    """Generate alternate bounty views for discovery and maintenance."""
    now = datetime.now(timezone.utc)

    def parse_dt(value: str):
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    def age_days(bounty: Dict[str, Any]) -> int:
        created = parse_dt(bounty.get("created_at", ""))
        return (now - created).days if created else 0

    beginner = find_beginner_friendly_bounties(bounty_data)
    stale = [b for b in bounty_data if age_days(b) >= 180 and b.get("status", "").lower() == "open"]

    unassigned = [b for b in bounty_data if b["status"] == "open"]
    without_refs = sum(map(no_referenced_work, unassigned))
    linked = sum(map(has_linked_work, unassigned))
    flagged = [b for b in bounty_data if (b.get("pr_references") or {}).get("merged")]
    views = [
        ("unassigned.md", "# Unassigned Bounties", unassigned, "unassigned"),
        ("possibly-resolved.md", "# Possibly Resolved Bounties", flagged, "value"),
        ("new-bounties.md", "# New Bounties", bounty_data, "new"),
        ("recently-active.md", "# Recently Active Bounties", bounty_data, "updated"),
        ("stale-bounties.md", "# Stale Bounties", stale, "old"),
        ("starter-bounties.md", "# Starter Bounties", beginner, "updated"),
    ]

    for filename, title, bounties, sort_by in views:
        _generate_markdown_page(
            filename=str(Path(bounties_dir) / filename),
            title=title,
            page_bounties=bounties,
            all_bounty_data=bounty_data,
            conversion_rates=conversion_rates,
            total_bounties=total_bounties,
            nav_relative_path="",
            sort_by=sort_by,
            extra_content={
                "unassigned.md": (
                    f"**{without_refs} of {len(unassigned)}** have no open or merged PR references "
                    "in a checked timeline. These appear first. "
                    f"**{linked}** have linked work. **{len(unassigned) - linked - without_refs}** "
                    "have unavailable PR history. Read the discussion and ask the maintainer before starting."
                ),
                "possibly-resolved.md": "Merged PRs reference these open issues. Check the remaining scope with the project maintainer.",
            }.get(filename, ""),
        )


def generate_summary_file(
    bounty_data: List[Dict[str, Any]], # Added bounty_data
    project_totals: Dict[str, Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    total_value: float,
    bounties_dir: str
) -> None:
    """
    Generate a summary markdown file for README reference.

    Args:
        bounty_data: List of bounty data
        project_totals: Dictionary of project totals
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        total_value: Total value of bounties
        bounties_dir: Bounties directory
    """
    languages = group_by_language(bounty_data)
    currencies_dict = group_by_currency(bounty_data)
    orgs = group_by_organization(bounty_data)
    currencies_count = len(currencies_dict)

    logger.info("Generating summary file")

    summary_file = f'{bounties_dir}/summary.md'

    # Build content
    #content = "## 📋 Open Bounties\n\n"
    #content += f"**[View Current Open Bounties →](/{bounties_dir}/all.md)**\n\n"

    # Add navigation badges with links to respective headers
    content = generate_navigation_section(
        total_bounties,
        len(languages),
        currencies_count, # Use calculated count
        len(orgs),
        len(conversion_rates),
        f"/{bounties_dir}/" # Correct relative path for summary in root data dir
    )

    # Projects section
    content += "## Projects\n\n"
    content += "| Project | Count | Estimated value |\n"
    content += "|----------|-------|-------|\n"

    # Add rows for major projects (those with more than 1 bounty)
    for owner, totals in sorted(project_totals.items(), key=lambda x: x[1]["value"], reverse=True):
        if totals["count"] > 0:
            # Add link to organization page
            org_link = format_organization_link(owner)
            content += f"| {org_link} | {totals['count']} | {totals['value']:,.2f} ERG |\n"

    # Add overall total
    content += f"| **Total** | **{total_bounties}** | **{total_value:,.2f} ERG** |\n\n"


    # Calculate currency totals using the module-level function
    currency_totals = calculate_currency_totals(bounty_data, conversion_rates)

    # Add currency breakdown
    content += "## Currencies\n\n"

    priced = sum(totals["priced"] for totals in currency_totals.values())
    content += (
        f"ERG estimates cover **{priced} of {total_bounties}** issues, including assigned work "
        "and possible partial fixes. [Rates and sources](currency_prices.md) · "
        "[Check exclusions](status.md#conversion-estimates)\n\n"
        "| Currency | Count | Native amount | Estimated ERG |\n"
        "|---|---:|---:|---:|\n"
    )
    for currency, totals in sorted(currency_totals.items(), key=lambda x: x[1]["value"], reverse=True):
        native = f"{totals['native']:,f}" if totals["native"] is not None else "—"
        estimate = f"{totals['value']:,.2f}" if totals["priced"] else "Excluded"
        content += f"| {format_currency_link(currency)} | {totals['count']} | {native} | {estimate} |\n"
    content += "\n"

    # Add language breakdown
    content += "## Languages\n\n"
    content += "| Language | Count | Percentage |\n"
    content += "|----------|-------|------------|\n"

    for lang, lang_bounties in sorted(languages.items(), key=lambda x: len(x[1]), reverse=True):
        count = len(lang_bounties)
        percentage = (count / total_bounties) * 100 if total_bounties > 0 else 0
        content += f"| {format_language_link(lang)} | {count} | {percentage:.1f}% |\n"

    if languages:
        content += f"\n[View all languages →](by_language/)\n\n"



    # Add footer with action buttons
    content += add_footer_buttons()

    # Wrap with guardrails
    final_content = wrap_with_guardrails(content, "# Summary of Bounties") # Use wrap_with_guardrails

    # Write to file
    # Cast Path to string for open()
    with open(str(summary_file), 'w', encoding='utf-8') as f:
        f.write(final_content)

    logger.info("Generated summary file")


def generate_proposals_file(proposals: List[Dict[str, Any]], bounties_dir: str) -> None:
    """Keep proposals out of all advertised reward counts and values."""
    content = (
        "These requests have no bounty label. The project maintainer decides whether to offer a reward. "
        "Amounts in issue titles are requests.\n\n"
        "[How to propose work](/docs/bounty-submission-guide.md) · [Listed bounties](all.md)\n\n"
    )
    for item in sorted(proposals, key=lambda issue: issue["html_url"].lower()):
        title = escape_markdown_link_text(item["title"])
        url = item["html_url"]
        project = url.split("/issues/")[0].removeprefix("https://github.com/")
        content += f"- [{project}#{item['number']}]({url}) {title}\n"
    if not proposals:
        content += "No open proposals found.\n"
    (Path(bounties_dir) / "proposals.md").write_text(
        wrap_with_guardrails(content, "# Bounty proposals"), encoding="utf-8"
    )


def generate_featured_bounties_file(
    bounty_data: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    total_bounties: int,
    total_value: float,
    # languages: Dict[str, List[Dict[str, Any]]], # Removed, calculated internally
    # currencies_dict: Dict[str, List[Dict[str, Any]]], # Removed, calculated internally
    # orgs: Dict[str, List[Dict[str, Any]]], # Removed, calculated internally
    bounties_dir: str
) -> None:
    """
    Generate a featured bounties markdown file.

    Args:
        bounty_data: List of bounty data
        conversion_rates: Dictionary of conversion rates
        total_bounties: Total number of bounties
        total_value: Total value of bounties
        # languages: Dictionary of languages and their bounties # Removed
        # currencies_dict: Dictionary of currencies and their bounties # Removed
        # orgs: Dictionary of organizations and their bounties # Removed
        bounties_dir: Bounties directory
    """
    languages = group_by_language(bounty_data) # Calculate internally
    currencies_dict = group_by_currency(bounty_data) # Calculate internally
    orgs = group_by_organization(bounty_data)
    currencies_count = len(currencies_dict)

    logger.info("Generating featured bounties file")

    # Find top bounties using the module-level function
    featured_bounties = find_featured_bounties(bounty_data, conversion_rates, count=2)

    featured_bounties_file = f'{bounties_dir}/featured_bounties.md'

    # Build content
    content = ""

    # Add navigation section
    content += generate_navigation_section(
        total_bounties,
        len(languages),
        currencies_count, # Use calculated count
        len(orgs),
        len(conversion_rates)
    )

    # Get current date for the week row
    current_date = datetime.now(timezone.utc).strftime("%b %d, %Y")

    # Write the featured bounties table
    content += "## Top Bounties by Estimated Value\n\n"
    content += "| Bounty | Organization | Estimate | Reward | Target issue |\n"
    content += "|--------|--------------|-------|----------|--------------|\n"

    # Add rows for featured bounties
    for bounty in featured_bounties:
        # Format links
        org_link = format_organization_link(bounty['owner'])
        currency_link = format_currency_link(bounty['currency'])

        # Calculate ERG equivalent
        erg_equiv = bounty["value"]

        content += f"| [{escape_markdown_link_text(bounty['title'])}]({target_issue_url(bounty)}) | {org_link} | {erg_equiv:,.2f} ERG | {bounty['amount']} {currency_link} | {upstream_status(bounty)} |\n"

    content += "\n## Scan Summary\n\n"
    content += "| Date | Open Bounties | [Estimated value](status.md#conversion-estimates) |\n"
    content += "|------|--------------|-------------|\n"
    content += f"| [{current_date}](all.md#all-bounties) | {total_bounties} | {total_value:,.2f} ERG |\n\n"

    # Add footer with action buttons
    content += add_footer_buttons()

    # Wrap with guardrails
    final_content = wrap_with_guardrails(content, "# Featured Bounties") # Use wrap_with_guardrails

    # Write to file
    # Cast Path to string for open()
    with open(str(featured_bounties_file), 'w', encoding='utf-8') as f:
        f.write(final_content)

    logger.info("Generated featured bounties file")
