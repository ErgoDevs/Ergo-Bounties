#!/usr/bin/env python3
"""Print a local health report for legacy submissions. Never create or edit issues."""

from __future__ import annotations

import datetime as dt
import argparse
import os
import re
import sys
from pathlib import Path

if __package__:
    from .triage_submission_prs import GitHub, collect_results, dashboard
else:
    from triage_submission_prs import GitHub, collect_results, dashboard


MARKER = "<!-- ergo-bounties-ops-status -->"
ROOT = Path(__file__).resolve().parents[1]


def file_age_hours(path: Path) -> float | None:
    if not path.exists():
        return None
    # A fresh Actions checkout gives even stale files a new mtime.
    stamp = re.search(r"<!-- Generated on: (.*?) -->", path.read_text(encoding="utf-8"))
    if not stamp:
        return None
    try:
        generated = dt.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return (dt.datetime.now(dt.timezone.utc) - generated).total_seconds() / 3600


def health_summary(results: list[dict]) -> list[str]:
    counts = {
        "open_submission_prs": len(results),
        "invalid": sum("invalid-submission" in r["labels"] for r in results),
        "stale": sum("stale-reservation" in r["labels"] for r in results),
        "waiting_upstream": sum("upstream-unmerged" in r["labels"] for r in results),
        "ready_review": sum("ready-review" in r["labels"] for r in results),
        "deferred": sum(r.get("deferred", False) for r in results),
    }
    data_age = file_age_hours(ROOT / "data" / "all.md")

    lines = [
        f"- Open legacy submission PRs: {counts['open_submission_prs']}",
        f"- Invalid: {counts['invalid']}",
        f"- Stale: {counts['stale']}",
        f"- Waiting upstream: {counts['waiting_upstream']}",
        f"- Ready review: {counts['ready_review']}",
        f"- Deferred checks: {counts['deferred']}",
    ]
    if data_age is None:
        lines.append("- Data freshness: `data/all.md` missing or undated")
    else:
        state = "ok" if data_age < 30 else "stale"
        lines.append(f"- Data freshness: {state} ({data_age:.1f} hours old)")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Accepted for compatibility. Output is always local.")
    parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "ErgoDevs/Ergo-Bounties")
    if not token:
        print("GITHUB_TOKEN or GH_TOKEN is required", file=sys.stderr)
        return 2

    gh = GitHub(repo, token)
    results = collect_results(gh)

    body = "\n".join(
        [
            MARKER,
            f"Updated: {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            "## Health",
            "",
            *health_summary(results),
            "",
            f"[Browse target issues](https://github.com/{repo}/blob/main/data/all.md) · "
            f"[Claim on the target project](https://github.com/{repo}/blob/main/docs/bounty-submission-guide.md)",
            "",
            dashboard(results).replace("](/docs/", f"](https://github.com/{repo}/blob/main/docs/"),
        ]
    )
    print(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
