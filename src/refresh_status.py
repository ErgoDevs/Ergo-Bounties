"""Summarize what a directory refresh could verify, without creating a GitHub issue."""

import datetime as dt
import re
from pathlib import Path

from .target_issue import has_linked_work


def generated_at(path: Path) -> dt.datetime | None:
    if not path.is_file():
        return None
    match = re.search(r"<!-- Generated on: (.*?) -->", path.read_text(encoding="utf-8"))
    if not match:
        return None
    try:
        stamp = dt.datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return stamp.replace(tzinfo=dt.timezone.utc)


RETRY_MARKER = "<!-- Retry incomplete checks -->"


def refresh_due(directory: Path, now: dt.datetime) -> bool:
    """Retry missing, incomplete, future-dated or previous-day publications."""
    stamp = generated_at(directory / "all.md")
    report = directory / "status.md"
    return (
        stamp is None or stamp > now or stamp.date() != now.date()
        or generated_at(report) != stamp
        or RETRY_MARKER in report.read_text(encoding="utf-8")
    )


def write_report(directory: Path, repo_count: int, bounties: list, proposal_count: int) -> None:
    # The pre-install refresh_due check must run with the standard library alone.
    from .api.currency_client import SOURCES, rate_key

    stamp = generated_at(directory / "all.md")
    if stamp is None:
        raise ValueError("Cannot verify the directory timestamp")
    unavailable = [b for b in bounties if b["pr_references"] is None]
    merged = sum(bool((b["pr_references"] or {}).get("merged")) for b in bounties)
    unassigned = [b for b in bounties if b["status"] == "open"]
    linked = sum(has_linked_work(b) for b in unassigned)
    multiple = sum(len((b["pr_references"] or {}).get("open", [])) > 1 for b in bounties)
    excluded = [b for b in bounties if not b["value"]]
    lines = [
        "<!-- GENERATED FILE - DO NOT EDIT DIRECTLY -->",
        f"<!-- Generated on: {stamp:%Y-%m-%d %H:%M:%S} -->",
        "",
        "# Directory status",
        "",
        f"Last published scan **{stamp:%Y-%m-%d %H:%M UTC}** across {repo_count} repositories.",
        "",
        "If this is over a day old, check the [latest workflow runs]"
        "(https://github.com/ErgoDevs/Ergo-Bounties/actions/workflows/update-bounties.yml). "
        "Always confirm availability on the target issue.",
        "",
        "| Check | Count |",
        "|---|---:|",
        f"| [Open bounty issues](all.md) | {len(bounties)} |",
        f"| [Unassigned](unassigned.md) | {len(unassigned)} |",
        f"| Unassigned issues with open or merged PR references | {linked} |",
        f"| Issues with multiple open PR references | {multiple} |",
        f"| [Issues with merged PR references](possibly-resolved.md) | {merged} |",
        f"| [Proposals outside totals](proposals.md) | {proposal_count} |",
        f"| Issues with unavailable PR history | {len(unavailable)} |",
        "",
        "Counts overlap. An issue can have multiple partial fixes. A missing reference does not "
        "guarantee availability. Read recent comments and ask the maintainer before starting.",
        "",
        "## Conversion estimates",
        "",
        f"[ERG estimates](currency_prices.md) cover **{len(bounties) - len(excluded)} of {len(bounties)}** "
        "issues. Only rewards with one clear amount and a usable rate are included.",
    ]
    if unavailable or any(rate_key(b["currency"]) in SOURCES for b in excluded):
        lines.extend(["", RETRY_MARKER])
    if excluded:
        lines += ["", "### Excluded from estimates", "",
                  "Confirm terms with the project. Multiple labels may describe different rewards.", ""]
        for b in excluded:
            options = b.get("reward_options", ())
            if len(options) > 1:
                reason = " / ".join(f"{n} {unit}" for n, unit in options)
            elif b["currency"] == "Not specified":
                reason = "No clear reward amount"
            else:
                note = ("no current ERG quote" if rate_key(b["currency"]) in SOURCES
                        else "no configured ERG quote")
                reason = f"{b['amount']} {b['currency']} ({note})"
            lines.append(f"- [{b['owner']}/{b['repo']}#{b['issue_number']}]({b['url']}) · {reason}")
    if unavailable:
        lines += ["", "## Check PR history on these issues", ""]
        for b in unavailable:
            lines.append(f"- [{b['owner']}/{b['repo']}#{b['issue_number']}]({b['url']})")
    (directory / "status.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    due = refresh_due(Path("data"), dt.datetime.now(dt.timezone.utc))
    print(f"due={str(due).lower()}")
