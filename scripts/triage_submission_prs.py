#!/usr/bin/env python3
"""Track legacy submission PRs against the actual decisions on target issues."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import sys
import time
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

if __name__ == "__main__" or not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.target_issue import target_status

VALID_STATUSES = {"in-progress", "awaiting-review", "reviewed", "paid"}
PLACEHOLDERS = {"", "YOUR_GITHUB_USERNAME", "YOUR_WALLET_ADDRESS", "YOUR_CONTACT_INFO"}
MARKER = "<!-- ergo-bounties-submission-triage -->"
LABELS = {
    "invalid-json": "d73a4a",
    "missing-wallet": "d73a4a",
    "upstream-unmerged": "fbca04",
    "ready-review": "0e8a16",
    "payment-ready": "5319e7",
    "stale-reservation": "d93f0b",
    "invalid-submission": "d73a4a",
    "duplicate-bounty": "fbca04",
}
LABEL_DESCRIPTIONS = {
    "invalid-json": "Submission JSON cannot be parsed",
    "missing-wallet": "Submission has no real wallet address",
    "upstream-unmerged": "Linked work PR is not merged yet",
    "ready-review": "Submission is ready for reviewer verification",
    "payment-ready": "Reviewed submission appears ready for payment",
    "stale-reservation": "Reservation passed expected completion",
    "invalid-submission": "Submission has blocking validation issues",
    "duplicate-bounty": "Another open PR claims same bounty",
}


class FetchError(Exception):
    """No trustworthy file or API response was available. Defer all PR actions."""


def retry_read(read):
    """Bound retries to idempotent reads. Never replay a write."""
    for attempt in range(3):
        try:
            return read()
        except HTTPError as exc:
            if attempt == 2 or (exc.code not in {408, 429} and exc.code < 500):
                raise
        except (OSError, HTTPException):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


class GitHub:
    def __init__(self, repo: str, token: str) -> None:
        self.repo = repo
        self.token = token

    def request(self, method: str, path: str, data: Any | None = None) -> Any:
        body = None if data is None else json.dumps(data).encode()
        req = Request(
            f"https://api.github.com{path}",
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "Ergo-Bounties-submission-triage",
            },
        )
        if body is not None:
            req.add_header("Content-Type", "application/json")
        def send():
            with urlopen(req, timeout=30) as response:
                if response.status == 204:
                    return None
                return json.loads(response.read().decode())

        return retry_read(send) if method == "GET" else send()

    def get_all(self, path: str) -> list[Any]:
        out: list[Any] = []
        page = 1
        while True:
            sep = "&" if "?" in path else "?"
            chunk = self.request("GET", f"{path}{sep}per_page=100&page={page}")
            if not chunk:
                return out
            out.extend(chunk)
            if len(chunk) < 100:
                return out
            page += 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Skip all GitHub writes")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "ErgoDevs/Ergo-Bounties"))
    parser.add_argument("--pr", type=int, help="Only triage one pull request")
    parser.add_argument("--comment", action="store_true", help="Create/update a triage comment on --pr")
    parser.add_argument("--apply-labels", action="store_true", help="Apply triage labels")
    parser.add_argument("--close-invalid", action="store_true", help="Close invalid submission PRs")
    parser.add_argument("--close-stale", action="store_true", help="Close stale/invalid PRs after grace period")
    parser.add_argument("--stale-grace-days", type=int, default=14)
    parser.add_argument("--write-dashboard", default="", help="Write markdown dashboard")
    parser.add_argument("--request-reviewer", action="store_true", help="Request/tag original issue author")
    parser.add_argument("--exit-zero", action="store_true", help="Exit 0 even when triage findings exist")
    return parser.parse_args()


def github_pr_url(value: str) -> tuple[str, str, int] | None:
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([1-9]\d*)", value, re.I)
    if not match:
        return None
    return match.group(1), match.group(2), int(match.group(3))


def md_text(value: object) -> str:
    """Escape user-controlled text for GitHub markdown output."""
    return (
        str(value)
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def normalize_bounty_id(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = github_issue_url(raw)
    if parsed:
        owner, repo, number = parsed
        return f"{owner.lower()}/{repo.lower()}#{number}"
    match = re.fullmatch(r"([^/\s]+)/([^#\s]+)#(\d+)", raw)
    if match:
        owner, repo, number = match.groups()
        return f"{owner.lower()}/{repo.lower()}#{number}"
    return raw.lower()


def claim_key(data: dict[str, Any]) -> str:
    """The target URL disambiguates short IDs such as ergo#1156."""
    original = str(data.get("original_issue_link") or "").strip()
    declared = normalize_bounty_id(data.get("bounty_id"))
    if declared.startswith("program-"):
        # Separate tutorials can link to the same program discussion.
        return normalize_bounty_id(data.get("work_link")) or declared
    if github_issue_url(original):
        return normalize_bounty_id(original)
    return declared


def read_submission(
    gh: GitHub, path: str, sha: str, raw_url: str = "", head_repo: str = ""
) -> tuple[dict[str, Any] | None, str | None]:
    """Only a successfully downloaded file can generate a validation finding."""
    raw = None
    parsed = urlparse(raw_url)
    if (parsed.scheme == "https" and parsed.netloc in {"github.com", "raw.githubusercontent.com"}
            and sha in parsed.path.split("/")):
        # Do not send the API token to a raw file URL or its redirect targets.
        def download():
            req = Request(raw_url, headers={"User-Agent": "Ergo-Bounties-submission-triage"})
            with urlopen(req, timeout=10) as response:
                if response.headers.get("Content-Type", "").startswith("text/html"):
                    raise HTTPException("unexpected HTML response")
                return response.read()

        try:
            raw = retry_read(download)
        except (OSError, HTTPException):
            pass

    if raw is None:
        repo = head_repo or gh.repo
        endpoint = f"/repos/{repo}/contents/{quote(path)}?ref={quote(sha, safe='')}"
        try:
            content = gh.request("GET", endpoint)
            if content.get("encoding") != "base64":
                raise FetchError("submission content unavailable at PR head")
            raw = base64.b64decode("".join(content["content"].split()), validate=True)
        except HTTPError as exc:
            raise FetchError(f"cannot fetch submission at PR head (HTTP {exc.code})") from exc
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise FetchError("cannot read submission at PR head") from exc

    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        return None, f"cannot parse JSON: {exc}"
    if not isinstance(data, dict):
        return None, "submission must be a JSON object"
    return data, None


def github_issue_url(value: str) -> tuple[str, str, int] | None:
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/(?:issues|pull)/([1-9]\d*)", value, re.I)
    if not match:
        return None
    return match.group(1), match.group(2), int(match.group(3))


def target_issue(gh: GitHub, data: dict[str, Any]) -> dict[str, str]:
    parsed = github_issue_url(str(data.get("original_issue_link", "")).strip())
    if not parsed:
        match = re.fullmatch(r"([\w.-]+)/([\w.-]+)#([1-9]\d*)", str(data.get("bounty_id", "")))
        if not match:
            return {}
        parsed = match.groups()
    owner, repo, number = parsed
    try:
        issue = gh.request("GET", f"/repos/{owner}/{repo}/issues/{number}")
        if not isinstance(issue, dict) or "state" not in issue:
            raise FetchError("incomplete target issue response")
        return {
            "url": issue["html_url"],
            "status": "PR only" if "pull_request" in issue else target_status(issue),
            "author": (issue.get("user") or {}).get("login", ""),
            "assignees": ", ".join(a["login"] for a in issue.get("assignees", [])),
        }
    except (OSError, HTTPException, ValueError, KeyError) as exc:
        raise FetchError("cannot check target issue") from exc


def submission_labels(data: dict[str, Any], issues: list[str], linked_merged: bool | None) -> set[str]:
    labels: set[str] = set()
    status = str(data.get("status", "")).lower()
    joined = "\n".join(issues)
    if "wallet_address" in joined:
        labels.add("missing-wallet")
    if "not merged" in joined:
        labels.add("upstream-unmerged")
    if "expired" in joined:
        labels.add("stale-reservation")
    if "duplicate" in joined:
        labels.add("duplicate-bounty")
    fatal_words = ("missing", "placeholder", "invalid", "must be", "does not match", "expected one of",
                   "is not YYYY-MM-DD", "submissions require")
    if any(word in joined for word in fatal_words):
        labels.add("invalid-submission")
    if not issues and status == "awaiting-review" and linked_merged is True:
        labels.add("ready-review")
    if not issues and status == "reviewed":
        labels.add("payment-ready")
    return labels


def validate_submission(
    gh: GitHub,
    pr: dict[str, Any],
    file_path: str,
    data: dict[str, Any],
    bounty_claims: dict[str, list[int]],
    target: dict[str, str] | None = None,
) -> tuple[list[str], set[str], str, bool | None, str, dt.date | None]:
    issues: list[str] = []
    required = [
        "contributor",
        "wallet_address",
        "work_link",
        "work_title",
        "payment_currency",
        "bounty_value",
        "status",
        "submission_date",
    ]
    status = str(data.get("status", "")).lower()
    linked_merged: bool | None = None
    if target is None:
        target = target_issue(gh, data)
    reviewer = target.get("author", "")
    expected_date: dt.date | None = None

    for key in required:
        value = data.get(key)
        if key in {"work_link", "submission_date"} and status == "in-progress":
            continue
        if str(value or "").strip() in PLACEHOLDERS:
            issues.append(f"`{key}` is missing or still a placeholder")

    if data.get("original_issue_link") and not github_issue_url(str(data["original_issue_link"])):
        issues.append("`original_issue_link` must be a GitHub issue or PR URL")

    if type(data.get("bounty_value")) not in (int, float) or data["bounty_value"] <= 0:
        issues.append("`bounty_value` must be a positive number")

    if data.get("contact_method") == "YOUR_CONTACT_INFO":
        issues.append("`contact_method` is still a placeholder")

    if status not in VALID_STATUSES or status != data.get("status"):
        issues.append(f"`status` is `{data.get('status')}`, expected one of {', '.join(sorted(VALID_STATUSES))}")

    expected = str(data.get("expected_completion", "")).strip()
    if status == "in-progress" and expected:
        try:
            expected_date = dt.date.fromisoformat(expected)
            if expected_date < dt.date.today():
                issues.append(f"in-progress reservation expired on `{expected}`")
        except ValueError:
            issues.append("`expected_completion` is not YYYY-MM-DD")

    submission_date = str(data.get("submission_date", "")).strip()
    if submission_date:
        try:
            dt.date.fromisoformat(submission_date)
        except ValueError:
            issues.append("`submission_date` is not YYYY-MM-DD")

    work_link = str(data.get("work_link", "")).strip()
    if work_link:
        parsed = github_pr_url(work_link)
        if not parsed:
            issues.append("`work_link` must be a GitHub pull request URL")
        else:
            owner, repo, number = parsed
            try:
                linked = gh.request("GET", f"/repos/{owner}/{repo}/pulls/{number}")
                if not isinstance(linked, dict) or not isinstance(linked.get("merged"), bool):
                    raise FetchError("incomplete linked PR response")
                linked_merged = linked["merged"]
                if status in {"awaiting-review", "reviewed", "paid"} and not linked.get("merged"):
                    issues.append(f"linked work PR `{owner}/{repo}#{number}` is not merged")
                if linked.get("state") == "closed" and not linked.get("merged"):
                    issues.append(f"linked work PR `{owner}/{repo}#{number}` closed unmerged")
            except (OSError, HTTPException, ValueError) as exc:
                raise FetchError(f"cannot fetch linked work PR `{owner}/{repo}#{number}`") from exc

    if status == "paid":
        if not isinstance(data.get("payment_tx_id"), str) or not data["payment_tx_id"].strip():
            issues.append("`paid` submissions require `payment_tx_id`")
        payment_date = str(data.get("payment_date") or "").strip()
        if not payment_date:
            issues.append("`paid` submissions require `payment_date`")
        else:
            try:
                dt.date.fromisoformat(payment_date)
            except ValueError:
                issues.append("`payment_date` is not YYYY-MM-DD")

    if status == "reviewed" and target.get("status") != "approved":
        issues.append("target maintainer approval not confirmed")

    if str(data.get("contributor", "")).strip().lower() != pr["user"]["login"].lower():
        issues.append(f"`contributor` does not match PR author `{pr['user']['login']}`")

    bounty_id = claim_key(data)
    duplicates = [n for n in bounty_claims.get(bounty_id, []) if n != pr["number"]]
    if bounty_id and duplicates:
        issues.append(f"duplicate bounty claim also open in PR(s): {', '.join(f'#{n}' for n in duplicates)}")

    prefixed = [f"{file_path}: {issue}" for issue in issues]
    return prefixed, submission_labels(data, issues, linked_merged), bounty_id, linked_merged, reviewer, expected_date


def pr_files_by_number(gh: GitHub, prs: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    return {pr["number"]: gh.get_all(f"/repos/{gh.repo}/pulls/{pr['number']}/files") for pr in prs}


def submission_data_by_pr(
    gh: GitHub,
    prs: list[dict[str, Any]],
    files_by_pr: dict[int, list[dict[str, Any]]] | None = None,
) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {}
    files_by_pr = files_by_pr or pr_files_by_number(gh, prs)
    for pr in prs:
        entries: list[dict[str, Any]] = []
        for item in files_by_pr.get(pr["number"], []):
            path = item["filename"]
            if item.get("status") != "removed" and re.fullmatch(r"submissions/[^/]+\.json", path):
                head = pr["head"]
                try:
                    data, error = read_submission(
                        gh, path, head["sha"], item.get("raw_url", ""),
                        (head.get("repo") or {}).get("full_name", ""),
                    )
                    entries.append({"path": path, "data": data, "error": error})
                except FetchError as exc:
                    entries.append({"path": path, "error": str(exc), "deferred": True})
        out[pr["number"]] = entries
    return out


def bounty_claims(submissions: dict[int, list[dict[str, Any]]]) -> dict[str, list[int]]:
    claims: dict[str, list[int]] = {}
    for pr_number, entries in submissions.items():
        for entry in entries:
            data = entry.get("data") or {}
            bounty_id = claim_key(data)
            if bounty_id:
                claims.setdefault(bounty_id, []).append(pr_number)
    return claims


def select_prs_to_triage(
    all_open_prs: list[dict[str, Any]],
    submissions: dict[int, list[dict[str, Any]]],
    pr_number: int | None,
) -> list[dict[str, Any]]:
    """By default, triage only PRs that actually edit submissions."""
    if pr_number:
        return [pr for pr in all_open_prs if pr["number"] == pr_number]
    return [pr for pr in all_open_prs if submissions.get(pr["number"])]


def triage_pr(
    gh: GitHub,
    pr: dict[str, Any],
    submissions: list[dict[str, Any]],
    claims: dict[str, list[int]],
    files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if files is None:
        files = gh.get_all(f"/repos/{gh.repo}/pulls/{pr['number']}/files")
    issues: list[str] = []
    labels: set[str] = set()
    bounty_ids: list[str] = []
    reviewers: set[str] = set()
    expired_dates: list[dt.date] = []
    deferred = False
    targets = []
    if not submissions:
        issues.append("no changed `submissions/*.json` file")
        labels.add("invalid-submission")

    for entry in submissions:
        path, data, error = entry["path"], entry.get("data"), entry.get("error")
        if entry.get("deferred"):
            deferred = True
            issues.append(f"{path}: {error}")
        elif error:
            issues.append(f"{path}: {error}")
            labels.add("invalid-submission")
            if error.startswith("cannot parse JSON:"):
                labels.add("invalid-json")
        elif isinstance(data, dict):
            try:
                target = target_issue(gh, data)
                new_issues, new_labels, bounty_id, merged, reviewer, expected_date = validate_submission(
                    gh, pr, path, data, claims, target
                )
            except FetchError as exc:
                deferred = True
                issues.append(f"{path}: {exc}")
                continue
            work = data["work_link"].strip() if merged is not None else None
            targets.append({**target, "work": work, "merged": merged})
            issues.extend(new_issues)
            labels.update(new_labels)
            if bounty_id:
                bounty_ids.append(bounty_id)
            if reviewer:
                reviewers.add(reviewer)
            if expected_date:
                expired_dates.append(expected_date)

    changed_non_submission = [
        item["filename"]
        for item in files
        if not item["filename"].startswith("submissions/") and item["filename"] != "submissions/README.md"
    ]
    if changed_non_submission:
        issues.append(f"unexpected non-submission file changes: {', '.join(changed_non_submission[:5])}")
        labels.add("invalid-submission")

    return {
        "number": pr["number"],
        "title": pr["title"],
        "author": pr["user"]["login"],
        "url": pr["html_url"],
        "issues": issues,
        "targets": targets,
        "deferred": deferred,
        "labels": [] if deferred else sorted(labels),
        "bounty_ids": sorted(set(bounty_ids)),
        "reviewers": sorted(reviewers),
        "expired_dates": sorted(expired_dates),
        "state": pr["state"],
    }


def render(results: list[dict[str, Any]]) -> str:
    lines = [MARKER, "### Submission triage"]
    for result in results:
        status = "check deferred" if result.get("deferred") else "needs attention" if result["issues"] else "looks valid"
        lines.append(f"- #{result['number']} {status}: {md_text(result['title'])}")
        for issue in result["issues"][:8]:
            lines.append(f"  - {issue}")
        if len(result["issues"]) > 8:
            lines.append(f"  - plus {len(result['issues']) - 8} more issue(s)")
    return "\n".join(lines) + "\n"


def dashboard(results: list[dict[str, Any]]) -> str:
    lines = [
        "# Legacy submission tracking",
        "",
        "New claims go to the [target issue](/docs/bounty-submission-guide.md). "
        "These PRs preserve earlier requests. A merge alone does not confirm an award.",
        "",
        f"Generated: {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "| Legacy PR | Target issue | Assigned to | Work PR | Checks |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        checks = ", ".join(result["labels"]) or ("check details" if result["issues"] else "passed")
        if result.get("deferred"):
            checks = "deferred · retry next run"
        for target in result.get("targets") or [{}]:
            issue = f"[{target['status']}]({target['url']})" if target.get("url") else "—"
            work = "—"
            if target.get("work"):
                state = "merged" if target["merged"] else "unmerged"
                work = f"[{state}]({target['work']})"
            assignees = md_text(target.get("assignees") or "—")
            title = md_text(result["title"])
            lines.append(f"| [#{result['number']}]({result['url']}) {title} | {issue} | {assignees} | {work} | {checks} |")
    if not results:
        lines.extend(["", "No open submission PRs."])
    return "\n".join(lines) + "\n"


def ensure_labels(gh: GitHub) -> None:
    existing = {item["name"] for item in gh.get_all(f"/repos/{gh.repo}/labels")}
    for name, color in LABELS.items():
        if name not in existing:
            gh.request(
                "POST",
                f"/repos/{gh.repo}/labels",
                {"name": name, "color": color, "description": LABEL_DESCRIPTIONS[name]},
            )


def apply_labels(gh: GitHub, result: dict[str, Any]) -> None:
    if result.get("deferred"):
        return
    current = {item["name"] for item in gh.get_all(f"/repos/{gh.repo}/issues/{result['number']}/labels")}
    managed = set(LABELS)
    wanted = set(result["labels"])
    for name in sorted(wanted - current):
        gh.request("POST", f"/repos/{gh.repo}/issues/{result['number']}/labels", {"labels": [name]})
    for name in sorted((current & managed) - wanted):
        gh.request("DELETE", f"/repos/{gh.repo}/issues/{result['number']}/labels/{name}")


def upsert_comment(gh: GitHub, pr_number: int, body: str) -> None:
    comments = gh.get_all(f"/repos/{gh.repo}/issues/{pr_number}/comments")
    existing = next((item for item in comments if MARKER in item.get("body", "")), None)
    if existing:
        gh.request("PATCH", f"/repos/{gh.repo}/issues/comments/{existing['id']}", {"body": body})
    else:
        gh.request("POST", f"/repos/{gh.repo}/issues/{pr_number}/comments", {"body": body})


def request_reviewers_or_tag(gh: GitHub, result: dict[str, Any]) -> None:
    reviewers = [name for name in result["reviewers"] if name.lower() != result["author"].lower()]
    if not reviewers:
        return
    try:
        gh.request("POST", f"/repos/{gh.repo}/pulls/{result['number']}/requested_reviewers", {"reviewers": reviewers})
    except HTTPError:
        upsert_comment(
            gh,
            result["number"],
            render([result]) + "\nReviewer hint: " + ", ".join(f"@{name}" for name in reviewers) + "\n",
        )


def should_close_stale(result: dict[str, Any], grace_days: int) -> bool:
    if result.get("deferred") or "stale-reservation" not in result["labels"]:
        return False
    today = dt.date.today()
    return any((today - expected).days >= grace_days for expected in result["expired_dates"])


def should_close_invalid(result: dict[str, Any]) -> bool:
    if result.get("deferred"):
        return False
    labels = set(result["labels"])
    # The project decides between overlapping requests, including restored claims.
    if labels & {"invalid-json", "missing-wallet"}:
        return True
    fatal_bits = (
        "contributor` does not match",
        "`status` is",
        "`work_link` must be",
        "closed unmerged",
        "unexpected non-submission file changes",
    )
    return any(any(bit in issue for bit in fatal_bits) for issue in result["issues"])


def close_pr(gh: GitHub, result: dict[str, Any], reason: str) -> None:
    upsert_comment(gh, result["number"], render([result]) + f"\nClosing: {reason}.\n")
    gh.request("PATCH", f"/repos/{gh.repo}/pulls/{result['number']}", {"state": "closed"})


def collect_results(gh: GitHub, pr_number: int | None = None) -> list[dict[str, Any]]:
    """Use the same submission-only population for local reports."""
    open_prs = gh.get_all(f"/repos/{gh.repo}/pulls?state=open")
    files = pr_files_by_number(gh, open_prs)
    submissions = submission_data_by_pr(gh, open_prs, files)
    claims = bounty_claims(submissions)
    prs = select_prs_to_triage(open_prs, submissions, pr_number)
    if pr_number and not prs:
        prs = [gh.request("GET", f"/repos/{gh.repo}/pulls/{pr_number}")]
        files.update(pr_files_by_number(gh, prs))
        submissions.update(submission_data_by_pr(gh, prs, files))
    return [triage_pr(gh, pr, submissions[pr["number"]], claims, files[pr["number"]]) for pr in prs]


def main() -> int:
    args = parse_args()
    archive = Path(__file__).resolve().parents[1] / "submissions" / "triage.md"
    if args.write_dashboard and Path(args.write_dashboard).resolve() == archive.resolve():
        print("Preserve the legacy index. Write the dashboard to a separate file.", file=sys.stderr)
        return 2
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("GITHUB_TOKEN or GH_TOKEN is required", file=sys.stderr)
        return 2
    if args.comment and not args.pr:
        print("--comment requires --pr", file=sys.stderr)
        return 2

    gh = GitHub(args.repo, token)
    results = collect_results(gh, args.pr)
    body = render(results)
    print(body)

    actionable = [r for r in results if not r["deferred"] and r["state"] == "open" and not args.dry_run]
    if args.apply_labels and actionable:
        ensure_labels(gh)
        for result in actionable:
            apply_labels(gh, result)

    for result in actionable:
        if args.comment:
            upsert_comment(gh, result["number"], body)
        if args.request_reviewer:
            request_reviewers_or_tag(gh, result)
        if args.close_stale and should_close_stale(result, args.stale_grace_days):
            close_pr(gh, result, "stale reservation exceeded grace period")
        elif args.close_invalid and should_close_invalid(result):
            close_pr(gh, result, "submission has blocking validation failures")

    if args.write_dashboard:
        with open(args.write_dashboard, "w", encoding="utf-8") as handle:
            handle.write(dashboard(results))

    if args.exit_zero:
        return 0
    return 1 if any(result["issues"] for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
