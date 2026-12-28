#!/usr/bin/env python3
"""
Markdown Templates and Utilities Module

This module provides templates and utility functions for generating markdown content:
- Table generators for different bounty views
- Navigation and filter section generators
- Header and footer templates
- Guardrail wrappers for protecting generated content

These utilities ensure consistent formatting across all generated markdown files.
"""

import re
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timezone
from urllib.parse import urlparse

from ..target_issue import has_linked_work, no_referenced_work
from .common import (
    format_navigation_badges,
    add_footer_buttons,
    get_currency_filename,
    get_language_filename,
    format_currency_link,
    format_organization_link,
    format_language_link,
    get_current_timestamp,
    wrap_with_guardrails,
    escape_markdown_cell,
    escape_markdown_link_text,
)

# Configure logging
logger = logging.getLogger(__name__)


def _is_github_url(value: str) -> bool:
    parsed = urlparse(str(value))
    return parsed.scheme == "https" and parsed.netloc.lower() == "github.com"


def _safe_markdown_link(text: Any, url: Any) -> str:
    escaped = escape_markdown_link_text(text)
    url_text = str(url or "")
    return f"[{escaped}]({url_text})" if _is_github_url(url_text) else escaped

def target_issue_url(bounty: Dict[str, Any]) -> str:
    """Only link a claim to its exact GitHub issue, never to a PR or a template."""
    url = str(bounty.get("url") or "")
    expected = f"https://github.com/{bounty['owner']}/{bounty['repo']}/issues/{bounty['issue_number']}"
    if re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/issues/[1-9]\d*", url) and url.lower() == expected.lower():
        return url
    return ""


def upstream_status(bounty: Dict[str, Any]) -> str:
    """Display the upstream decision separately from evidence of related work."""
    url = target_issue_url(bounty)
    if not url:
        return "Check source"
    status = bounty.get("status", "open").lower()
    assignees = ", ".join(escape_markdown_cell(login) for login in bounty.get("assignees", []))
    references = bounty.get("pr_references")
    parts = []
    if status != "open":
        parts.append(status.capitalize())
    if assignees:
        parts.append(assignees)
    if references is None:
        parts.append("PR history unavailable")
    else:
        project = url.rsplit("/issues/", 1)[0]
        for state, caption in (("merged", "possibly-resolved"), ("open", "Open PRs")):
            links = [f"[#{number}]({project}/pull/{number})" for number in references.get(state, [])]
            if links:
                parts.append(f"{caption} {', '.join(links)}")
    # Jump to the composer only on a fresh issue. Otherwise read the discussion first.
    if bounty.get("locked") or status == "locked":
        action = f"[View issue]({url})"
        if status != "locked":
            parts.append("Locked")
    elif (status == "open" and not assignees and not bounty.get("comments")
            and bounty.get("amount") not in (None, "Not specified", "Ongoing")
            and len(bounty.get("reward_options", ())) <= 1
            and no_referenced_work(bounty)):
        action = f"[Ask to claim]({url}#issuecomment-new)"
    else:
        action = f"[Discuss]({url})"
    return "<br>".join([action, *parts])


def generate_navigation_section(
    total_bounties: int, 
    languages_count: int, 
    currencies_count: int, 
    orgs_count: int, 
    conversion_rates_count: int, 
    relative_path: str = ""
) -> str:
    """
    Generate a navigation section with badges for markdown files.
    
    Args:
        total_bounties: Total number of bounties
        languages_count: Number of languages
        currencies_count: Number of currencies
        orgs_count: Number of organizations
        conversion_rates_count: Number of conversion rates
        relative_path: Relative path for links
        
    Returns:
        Formatted navigation section as markdown
    """
    content = "## Navigation\n\n"
    content += format_navigation_badges(
        total_bounties, 
        languages_count, 
        currencies_count, 
        orgs_count, 
        conversion_rates_count, 
        relative_path
    )
    content += "\n\n"
    return content

def generate_filter_section(
    languages: Dict[str, List[Dict[str, Any]]], 
    currencies_dict: Dict[str, List[Dict[str, Any]]], 
    orgs: Dict[str, List[Dict[str, Any]]],
    path_prefix: str = ""
) -> str:
    """
    Generate a filter section for markdown files.
    
    Args:
        languages: Dictionary of languages and their bounties
        unassigned: Open issues without an assignment or a claim status
        currencies_dict: Dictionary of currencies and their bounties
        orgs: Dictionary of organizations and their bounties
        path_prefix: Prefix for paths in links
        
    Returns:
        Formatted filter section as markdown
    """
    content = "## Filter Bounties\n\n"
    
    # Programming Languages
    content += "**By Programming Language:** "
    lang_links = []
    for lang_name, lang_bounties_list in languages.items():
        lang_links.append(f"[{lang_name} ({len(lang_bounties_list)})]({path_prefix}by_language/{get_language_filename(lang_name)}.md)")
    content += " • ".join(lang_links)
    content += "\n\n"
    
    # Currencies
    content += "**By Currency:** "
    currency_links = []
    for currency_name, currency_bounties_list in currencies_dict.items():
        currency_file_name = get_currency_filename(currency_name)
        currency_links.append(f"[{currency_name} ({len(currency_bounties_list)})]({path_prefix}by_currency/{currency_file_name}.md)")
    content += " • ".join(currency_links)
    content += "\n\n"
    
    # Organizations
    content += "**By Organization:** "
    org_links = []
    for org_name, org_bounties_list in orgs.items():
        org_links.append(f"[{org_name} ({len(org_bounties_list)})]({path_prefix}by_org/{org_name.lower()}.md)")
    content += " • ".join(org_links)
    content += "\n\n"
    
    return content

def generate_standard_bounty_table(
    bounties: List[Dict[str, Any]],
    conversion_rates: Dict[str, float],
    show_org: bool = True,
    show_language: bool = True,
    sort_by: str = "value",
    link_prefix: str = "",
) -> str:
    """
    Generate a standard bounty table for markdown files with configurable columns.

    Args:
        bounties: List of bounty data
        conversion_rates: Dictionary of conversion rates
        show_org: Whether to include the Organisation column.
        show_language: Whether to include the Primary Language column.

    Returns:
        Formatted bounty table as markdown
    """
    from ..api.currency_client import erg_value

    # Dynamically build header and separator
    header_parts = []
    separator_parts = []
    if show_org:
        header_parts.append("Organisation")
        separator_parts.append("---")
    header_parts.extend(["Bounty", "Value", "Age", "Updated", "Comments"])
    separator_parts.extend(["---", "---", "---", "---", "---"])
    if show_language:
        header_parts.append("Primary Language")
        separator_parts.append("---")
    header_parts.append("Target issue")
    separator_parts.append("---")

    content = "|" + "|".join(header_parts) + "|\n"
    content += "|" + "|".join(separator_parts) + "|\n"

    def parse_github_date(value: str):
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    def format_age(value: str) -> str:
        parsed = parse_github_date(value)
        if not parsed:
            return "-"
        days = max((datetime.now(timezone.utc) - parsed).days, 0)
        return "today" if days == 0 else f"{days}d"

    def sort_key(bounty: Dict[str, Any]):
        if sort_by == "new":
            return parse_github_date(bounty.get("created_at", "")) or datetime.min.replace(tzinfo=timezone.utc)
        if sort_by == "updated":
            return parse_github_date(bounty.get("updated_at", "")) or datetime.min.replace(tzinfo=timezone.utc)
        if sort_by == "old":
            return parse_github_date(bounty.get("created_at", "")) or datetime.max.replace(tzinfo=timezone.utc)
        value = erg_value(bounty["amount"], bounty["currency"], conversion_rates)
        if sort_by == "unassigned":
            return no_referenced_work(bounty), value
        return value

    sorted_bounties = sorted(bounties, key=sort_key, reverse=(sort_by != "old"))

    # Add rows for each bounty
    for bounty in sorted_bounties:
        owner = bounty["owner"]
        repo_name = bounty["repo"]
        title = bounty["title"].strip()
        amount = bounty["amount"]
        currency = bounty["currency"]
        primary_lang = bounty["primary_lang"]

        value = erg_value(amount, currency, conversion_rates)
        options = bounty.get("reward_options", ())
        if len(options) > 1:
            value_display = "Confirm reward · " + " / ".join(f"{n} {unit}" for n, unit in options)
        elif amount in {"Not specified", "Ongoing"}:
            value_display = str(amount)
        elif currency == "ERG":
            value_display = f"Σ{amount}"
        elif value > 0:
            estimate = f"~Σ{value:,.2f}" if value >= 0.01 else "<Σ0.01"
            value_display = f"{amount} {currency} ({estimate})"
        else:
            value_display = f"{amount} {currency} (no ERG quote)"

        repo_url = f"https://github.com/{owner}/{repo_name}"
        bounty_display = (
            f"{_safe_markdown_link(repo_name, repo_url)}/"
            f"{_safe_markdown_link(title, target_issue_url(bounty))}"
        )

        # Add organization and language links (only if shown)
        org_link = format_organization_link(owner, prefix=link_prefix) if show_org else ""
        primary_lang_link = format_language_link(primary_lang, prefix=link_prefix) if show_language else ""

        age_display = format_age(bounty.get("created_at", ""))
        updated_display = format_age(bounty.get("updated_at", ""))
        comments = bounty.get("comments", 0)

        # Build row dynamically
        row_parts = []
        if show_org:
            row_parts.append(org_link)
        row_parts.extend([
            bounty_display,
            escape_markdown_cell(value_display),
            age_display,
            updated_display,
            str(comments),
        ])
        if show_language:
            row_parts.append(primary_lang_link)
        row_parts.append(upstream_status(bounty))

        content += f"| {' | '.join(row_parts)} |\n"
    return content


def update_readme_badges(
    total_bounties: int,
    total_value: float,
    high_value_count: int,
    languages: Dict[str, List[Dict[str, Any]]],
    *,
    unassigned: Optional[List[Dict[str, Any]]] = None,
    priced_count: Optional[int] = None,
) -> bool:
    """
    Update the badges in the README.md file.
    
    Args:
        total_bounties: Total number of bounties
        total_value: Total ERG value of all bounties
        high_value_count: Number of high-value bounties
        languages: Dictionary of languages and their bounties
        
    Returns:
        True if successful, False otherwise
    """
    try:
        readme_path = "README.md"

        with open(readme_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # --- Helper for language badge update ---
        def _update_language_badge_line(line: str, langs_data: Dict[str, List[Dict[str, Any]]]) -> str:
            if "/data/by_language/" in line and "img.shields.io" in line:
                match = re.search(r'/data/by_language/(\w+)\.md.*img\.shields\.io/badge/([^-%]+)-\d+-([0-9A-F]+)', line)
                if match:
                    lang_name_in_url, badge_text, badge_color = match.groups()
                    lang_key = next((k for k in langs_data if k.lower() == lang_name_in_url), None)
                    if lang_key:
                        count = len(langs_data[lang_key])
                        new_badge_part = f'{badge_text}-{count}-{badge_color}'
                        updated_line = re.sub(r'badge/([^-%]+)-\d+-[0-9A-F]+', f'badge/{new_badge_part}', line)
                        logger.debug(f"Updated language badge line for {lang_key}: {updated_line}")
                        return updated_line
                    else:
                        logger.debug(f"No matching language key found for URL language '{lang_name_in_url}' in line: {line}")
                else:
                    logger.debug(f"Language badge line format not matched: {line}")
            return line # Return original line if no match or update needed

        def update_unassigned(line: str) -> str:
            if unassigned is None or "<!-- Unassigned work -->" not in line:
                return line
            linked = sum(has_linked_work(b) for b in unassigned)
            return (
                f"**{linked} of {len(unassigned)}** [unassigned issues](/data/unassigned.md) "
                "already reference open or merged PRs. <!-- Unassigned work -->"
                if unassigned else "There are no unassigned issues in this scan. <!-- Unassigned work -->"
            )

        # --- Define replacement rules ---
        rules = [
            # 1. General path replacement
            lambda line: line.replace("/bounties/", "/data/"),
            # 2. Specific badge value updates
            (r'Open%20Bounties-\d+(?:\+|%2B)?-4CAF50', f'Open%20Bounties-{total_bounties}%2B-4CAF50'),
            (r'(?:Estimated|Total)%20Value-[\d,.]+%20ERG-2196F3', f'Estimated%20Value-{total_value:,.2f}%20ERG-2196F3'),
            (r'High%20Value-\d+(?:\+|%2B)?%20Over%201000%20ERG-FFC107', f'High%20Value-{high_value_count}%2B%20Over%201000%20ERG-FFC107'),
            # 3. Language badge update (using helper)
            lambda line: _update_language_badge_line(line, languages),
            update_unassigned,
            lambda line: (
                f"[ERG estimates](/data/status.md#conversion-estimates) cover "
                f"**{priced_count} of {total_bounties}** issues. <!-- Price coverage -->"
                if priced_count is not None and "<!-- Price coverage -->" in line else line
            ),
            # 4. Timestamp update
            lambda line: (
                f"**Last refresh** {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} · "
                "[Scan results and rate availability](/data/status.md) <!-- Latest Update: UTC -->"
                if "Latest Update:" in line else line
            ),
        ]

        # --- Apply rules line by line ---
        new_lines = []
        for line in content.splitlines():
            processed_line = line
            for rule in rules:
                if callable(rule):
                    processed_line = rule(processed_line)
                else:
                    pattern, replacement = rule
                    processed_line = re.sub(pattern, replacement, processed_line)

            if processed_line != line:
                logger.debug(f"Updated README line: {processed_line}")


            new_lines.append(processed_line)

        # Write the modified content back, ensuring a single trailing newline
        with open(readme_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(new_lines).rstrip() + '\n')
            
        logger.info("Updated README.md badges successfully")
        return True
        
    except Exception as e:
        logger.error(f"Error updating README.md badges: {e}")
        return False

def update_partially_generated_file(
    file_path: str,
    start_marker: str,
    end_marker: str,
    new_content: str
) -> bool:
    """
    Update a section of a file between two markers.
    
    Args:
        file_path: Path to the file to update
        start_marker: Start marker text
        end_marker: End marker text
        new_content: New content to insert between markers
        
    Returns:
        True if successful, False otherwise
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        # Find the content between the markers
        pattern = f"({re.escape(start_marker)})(.*?)({re.escape(end_marker)})"
        match = re.search(pattern, content, re.DOTALL)
        
        if match:
            # Replace the content between the markers
            updated_content = content.replace(
                match.group(0),
                f"{start_marker}\n\n{new_content}\n\n{end_marker}"
            )
            
            # Write the updated content back to the file
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(updated_content)
                
            logger.info(f"Updated section in {file_path} successfully")
            return True
        else:
            logger.error(f"Could not find markers in {file_path}")
            return False
            
    except Exception as e:
        logger.error(f"Error updating {file_path}: {e}")
        return False

# Removed wrap_with_full_guardrails as it was redundant (just called wrap_with_guardrails)
