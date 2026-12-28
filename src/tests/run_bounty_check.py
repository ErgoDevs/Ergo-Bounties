#!/usr/bin/env python3
"""Validate generated bounty output files."""

import logging
import re
import sys
from collections import Counter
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

ISSUE_LINK = re.compile(r"(?<!\\)\]\((https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)\)")


def issue_rows(markdown: str) -> Counter:
    """Count each row once, even when both the title and action link to the issue."""
    return Counter(
        match.group(1).lower() for line in markdown.splitlines()
        if line.startswith("| ") and (match := ISSUE_LINK.search(line))
    )


def category_errors(directory: Path, category: str, expected: Counter, summary: str) -> list[str]:
    """Each grouping must partition all issues and agree with every summary link."""
    errors = []
    actual = Counter()
    counts = {}
    for page in (directory / category).glob("*.md"):
        rows = issue_rows(page.read_text(encoding="utf-8"))
        if not rows:
            errors.append(f"Empty or stale page {page.name}")
        actual.update(rows)
        counts[page.name] = sum(rows.values())
    if actual != expected:
        errors.append(f"{sum((expected - actual).values())} missing, "
                      f"{sum((actual - expected).values())} extra or repeated issues")
    listed = re.findall(rf"\]\({category}/([^/()]+\.md)\) \| (\d+) \|", summary)
    if len(listed) != len(counts) or {name: int(n) for name, n in listed} != counts:
        errors.append("Summary links or counts differ from generated pages")
    return errors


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
        action = line.rsplit("|", 2)[-2].strip().lower()
        expected = (f"[ask to claim]({url}#issuecomment-new)", f"[discuss]({url})")
        if "<br>locked" in action:
            expected = (f"[view issue]({url})",)
        if not action.startswith(expected):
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

    summary_file = bounties_dir / "summary.md"
    if all_bounties.is_file() and summary_file.is_file():
        primary_text = all_bounties.read_text(encoding="utf-8")
        expected = issue_rows(primary_text)
        summary_text = summary_file.read_text(encoding="utf-8")
        for category in ("by_language", "by_currency", "by_org"):
            errors = category_errors(bounties_dir, category, expected, summary_text)
            print_status(f"Checking {category}/ coverage", not errors, ", ".join(errors[:3]))
            if errors:
                overall_success = False
        for name in ("new-bounties.md", "recently-active.md"):
            page = bounties_dir / name
            if page.is_file() and issue_rows(page.read_text(encoding="utf-8")) != expected:
                print_status(f"Checking {name}", False, "Issue rows differ from all.md.")
                overall_success = False

    for page in bounties_dir.rglob("*.md"):
        errors = directory_errors(page.read_text(encoding="utf-8"), primary=page == all_bounties)
        if errors:
            print_status(f"Checking target issues in {page.name}", False, ", ".join(errors[:3]))
            overall_success = False

    high_value_file = bounties_dir / "high-value-bounties.md"
    if not README_PATH.is_file():
        print_status("Checking README", False, "Missing README.md.")
        overall_success = False
    elif summary_file.is_file():
        summary_text = summary_file.read_text(encoding="utf-8")
        readme_text = README_PATH.read_text(encoding="utf-8")
        total_match = re.search(r"\| \*\*Total\*\* \| \*\*(\d+)\*\* \| \*\*([\d,]+\.\d{2}) ERG\*\* \|", summary_text)
        open_badge = re.search(r"Open%20Bounties-(\d+)(?:\+|%2B)?-4CAF50", readme_text)
        value_badge = re.search(r"Estimated%20Value-([\d,]+\.\d{2})%20ERG-2196F3", readme_text)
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
            if report.is_file():
                priced = 0
                for line in primary_text.splitlines():
                    if line.startswith("| ") and (issue := ISSUE_LINK.search(line)):
                        # A title can contain escaped pipes. Read the cell after the issue URL.
                        value = line[issue.end():].partition("|")[2].partition("|")[0]
                        priced += int("Σ" in value)
                coverage = f"cover **{priced} of {all_count}** issues"
                if not all(coverage in page for page in (readme_text, status_text, summary_text)):
                    print_status("Checking estimate coverage", False, f"Expected {priced} of {all_count}.")
                    overall_success = False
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
        elif (high_value_count.group(1) != high_value_badge.group(1)
              or int(high_value_count.group(1)) != sum(issue_rows(high_value_text).values())):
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
