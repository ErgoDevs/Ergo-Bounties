#!/usr/bin/env python3
"""Validate generated bounty output files."""

import logging
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.refresh_status import generated_at

try:
    from colorama import Fore, Style, init

    init(autoreset=True)
    COLORED_OUTPUT = True
except ImportError:
    COLORED_OUTPUT = False

    class DummyStyle:
        def __getattr__(self, name):
            return ""

    Fore = DummyStyle()
    Style = DummyStyle()


SCRIPT_DIR = Path(__file__).parent.resolve()
PROJECT_ROOT = SCRIPT_DIR.parent.parent.resolve()
BOUNTIES_DIR = PROJECT_ROOT / "data"
README_PATH = PROJECT_ROOT / "README.md"

ISSUE_LINK = re.compile(r"\]\((https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)\)")


def directory_errors(markdown: str, *, primary: bool = False) -> list[str]:
    """Repeated action links and PR references are valid. Duplicate issue rows are not."""
    errors = []
    seen = set()
    if "filename=submissions/" in markdown or "/Ergo-Bounties/new/" in markdown:
        errors.append("Contains a legacy submission link")
    if primary and "|Organisation|Bounty|Value|" not in markdown:
        errors.append("Missing primary bounty table")
    for line in markdown.splitlines():
        if not line.startswith("| "):
            continue
        issue = ISSUE_LINK.search(line)
        if not issue:
            continue
        url = issue.group(1).lower()
        if primary and url in seen:
            errors.append(f"Duplicate issue row {url}")
        seen.add(url)
        if f"[ask to claim]({url}#issuecomment-new)" not in line.lower() and f"[discuss]({url})" not in line.lower():
            errors.append(f"Missing target issue action for {url}")
    if primary and len(seen) != count_bounty_table_rows(markdown):
        errors.append("Every bounty row must have a distinct target issue")
    return errors


def count_bounty_table_rows(markdown_text: str) -> int:
    """Count data rows in the primary bounty table."""
    lines = markdown_text.splitlines()
    in_table = False
    rows = 0
    for line in lines:
        if line.startswith("|Organisation|Bounty|Value|"):
            in_table = True
            continue
        if not in_table:
            continue
        if line.startswith("|---"):
            continue
        if not line.startswith("|"):
            break
        rows += 1
    return rows

logging.basicConfig(
    level=logging.INFO,
    format=(
        f"{Fore.CYAN}%(asctime)s{Style.RESET_ALL} - %(message)s"
        if COLORED_OUTPUT
        else "%(asctime)s - %(message)s"
    ),
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("bounty_check")


def print_header(title: str) -> None:
    width = 80
    line = "=" * width
    if COLORED_OUTPUT:
        print(f"\n{Fore.CYAN}{Style.BRIGHT}{line}")
        print(f"{Fore.CYAN}{Style.BRIGHT}{title.center(width)}")
        print(f"{Fore.CYAN}{Style.BRIGHT}{line}{Style.RESET_ALL}\n")
    else:
        print(f"\n{line}")
        print(title.center(width))
        print(f"{line}\n")


def print_status(message: str, status: bool, details: str = "") -> None:
    status_text = "PASS" if status else "FAIL"
    if COLORED_OUTPUT:
        color = Fore.GREEN if status else Fore.RED
        status_text = f"{color}{status_text}{Style.RESET_ALL}"
        print(f"{Fore.WHITE}{message}:{' ' * max(1, 50 - len(message))}{status_text}  {details}")
    else:
        print(f"{message}:{' ' * max(1, 50 - len(message))}{status_text}  {details}")


def validate_output_files(bounties_dir: Path) -> bool:
    logger.info("Validating output files in %s...", bounties_dir)
    overall_success = True

    key_files = [
        "all.md",
        "status.md",
        "proposals.md",
        "unassigned.md",
        "possibly-resolved.md",
        "summary.md",
        "featured_bounties.md",
        "currency_prices.md",
        "high-value-bounties.md",
        "new-bounties.md",
        "recently-active.md",
        "stale-bounties.md",
        "starter-bounties.md",
    ]

    for filename in key_files:
        file_path = bounties_dir / filename
        if file_path.exists() and file_path.stat().st_size > 0:
            print_status(f"Checking {filename}", True, "Found and not empty.")
        else:
            details = "Not found." if not file_path.exists() else "File is empty."
            print_status(f"Checking {filename}", False, details)
            overall_success = False

    all_bounties = bounties_dir / "all.md"
    report = bounties_dir / "status.md"
    stamp = generated_at(all_bounties)
    if stamp is None or generated_at(report) != stamp:
        print_status("Checking status timestamp", False, "Status must match the current directory scan.")
        overall_success = False
    if report.is_file():
        status_text = report.read_text(encoding="utf-8")
        for name in ("all.md", "unassigned.md", "possibly-resolved.md", "proposals.md"):
            view = bounties_dir / name
            if not view.is_file():
                continue
            view_text = view.read_text(encoding="utf-8")
            if name == "proposals.md":
                count = sum(line.startswith("- [") and bool(ISSUE_LINK.search(line))
                            for line in view_text.splitlines())
            else:
                count = count_bounty_table_rows(view_text)
            if f"]({name}) | {count} |" not in status_text:
                print_status(f"Checking status count for {name}", False, f"Expected {count}.")
                overall_success = False

    no_listings = all_bounties.exists() and count_bounty_table_rows(all_bounties.read_text(encoding="utf-8")) == 0
    for subdir_name in ["by_language", "by_currency", "by_org"]:
        subdir_path = bounties_dir / subdir_name
        if no_listings:
            if any(subdir_path.glob("*.md")):
                print_status(f"Checking {subdir_name}/ directory", False, "Stale category entries remain.")
                overall_success = False
            continue
        if not subdir_path.is_dir():
            print_status(f"Checking {subdir_name}/ directory", False, "Directory not found.")
            overall_success = False
            continue

        md_files = list(subdir_path.glob("*.md"))
        non_empty_md_files = [path for path in md_files if path.stat().st_size > 0]
        if non_empty_md_files:
            print_status(
                f"Checking {subdir_name}/ directory",
                True,
                f"Found {len(non_empty_md_files)} non-empty file(s).",
            )
        elif md_files:
            print_status(
                f"Checking {subdir_name}/ directory",
                False,
                "Directory exists, but all .md files are empty.",
            )
            overall_success = False
        else:
            print_status(
                f"Checking {subdir_name}/ directory",
                False,
                "Directory exists, but contains no .md files.",
            )
            overall_success = False

    for page in bounties_dir.rglob("*.md"):
        errors = directory_errors(page.read_text(encoding="utf-8"), primary=page == all_bounties)
        if errors:
            print_status(f"Checking target issues in {page.name}", False, ", ".join(errors[:3]))
            overall_success = False

    summary_file = bounties_dir / "summary.md"
    high_value_file = bounties_dir / "high-value-bounties.md"
    if summary_file.exists() and README_PATH.exists():
        summary_text = summary_file.read_text(encoding="utf-8")
        readme_text = README_PATH.read_text(encoding="utf-8")
        total_match = re.search(r"\| \*\*Total\*\* \| \*\*(\d+)\*\* \| \*\*([\d,]+\.\d{2}) ERG\*\* \|", summary_text)
        open_badge = re.search(r"Open%20Bounties-(\d+)(?:\+|%2B)?-4CAF50", readme_text)
        value_badge = re.search(r"Total%20Value-([\d,]+\.\d{2})%20ERG-2196F3", readme_text)
        if not total_match or not open_badge or not value_badge:
            print_status("Checking README summary badges", False, "Could not parse summary or README badges.")
            overall_success = False
        else:
            summary_count, summary_value = total_match.groups()
            if summary_count != open_badge.group(1) or summary_value != value_badge.group(1):
                print_status(
                    "Checking README summary badges",
                    False,
                    f"README has {open_badge.group(1)} / {value_badge.group(1)}, summary has {summary_count} / {summary_value}.",
                )
                overall_success = False
            else:
                print_status("Checking README summary badges", True, "README matches summary totals.")

        if total_match and all_bounties.exists():
            all_count = count_bounty_table_rows(all_bounties.read_text(encoding="utf-8"))
            summary_count = int(total_match.group(1))
            if all_count != summary_count:
                print_status(
                    "Checking all-bounty row count",
                    False,
                    f"all.md has {all_count} rows, summary has {summary_count}.",
                )
                overall_success = False
            else:
                print_status("Checking all-bounty row count", True, "all.md matches summary total.")

    if high_value_file.exists() and README_PATH.exists():
        high_value_text = high_value_file.read_text(encoding="utf-8")
        readme_text = README_PATH.read_text(encoding="utf-8")
        high_value_count = re.search(r"Total high-value bounties: \*\*(\d+)\*\*", high_value_text)
        high_value_badge = re.search(r"High%20Value-(\d+)(?:\+|%2B)?%20Over%201000%20ERG-FFC107", readme_text)
        if not high_value_count or not high_value_badge:
            print_status("Checking README high-value badge", False, "Could not parse high-value count or README badge.")
            overall_success = False
        elif high_value_count.group(1) != high_value_badge.group(1):
            print_status(
                "Checking README high-value badge",
                False,
                f"README has {high_value_badge.group(1)}, high-value page has {high_value_count.group(1)}.",
            )
            overall_success = False
        else:
            print_status("Checking README high-value badge", True, "README matches high-value page.")

    if overall_success:
        logger.info("All required output files validated successfully.")
    else:
        logger.error("Some output files/directories failed validation.")

    return overall_success


def main() -> int:
    print_header("Ergo Bounties Output Validation")
    logger.info("Validating output in directory: %s", BOUNTIES_DIR)
    return 0 if validate_output_files(BOUNTIES_DIR) else 1


if __name__ == "__main__":
    sys.exit(main())
