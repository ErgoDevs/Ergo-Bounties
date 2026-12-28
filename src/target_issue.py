"""Signals controlled by the target repository, shared by discovery and legacy triage."""

import re


def has_linked_work(bounty):
    """A same-project PR is evidence of work, never an assignment or a payout."""
    references = bounty.get("pr_references") or {}
    return bool(references.get("open") or references.get("merged"))


def no_referenced_work(bounty):
    """Only a successful timeline check can put an issue first in the unassigned view."""
    return bounty.get("pr_references") is not None and not has_linked_work(bounty)


def has_bounty_label(labels):
    """Require an upstream label to publish a reward. A proposal title is insufficient."""
    return any(
        re.match(r"^(?:bounty(?:$|\s*(?:[-:]\s*)?[$€£\d])|b-\s*[$€£\d]|[$€£]?\d.*\bbounty$)", label["name"].strip(), re.I)
        for label in labels
    )


def is_proposal(issue):
    """Explicit proposals are visible separately, without advertised amounts."""
    return issue["title"].lower().startswith("[bounty proposal]") or any(
        label["name"].lower() == "bounty:proposal" for label in issue.get("labels", [])
    )


def target_status(issue):
    """Payment and approval require explicit maintainer signals, never PR inference."""
    labels = {label["name"].strip().lower() for label in issue.get("labels", [])}
    if "bounty:paid" in labels:
        return "paid"
    if "bounty:cancelled" in labels:
        return "cancelled"
    if issue.get("state") != "open":
        return "closed"
    if not has_bounty_label(issue.get("labels", [])):
        return "unconfirmed"
    if "bounty:approved" in labels:
        return "approved"
    if "bounty:review" in labels:
        return "in review"
    if labels & {"reserved", "claimed", "in progress", "in-progress", "bounty:claimed", "bounty:in-progress"}:
        return "in progress"
    if issue.get("assignees"):
        return "assigned"
    return "locked" if issue.get("locked") else "open"
