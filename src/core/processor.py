#!/usr/bin/env python3
"""
Bounty Processor Module

This module is the core of the bounty finder system. It:
- Processes GitHub repositories and organizations to find bounties
- Extracts and normalizes bounty information
- Organizes bounties by various criteria (language, organization, currency)
- Calculates statistics and aggregates data

The processor acts as a bridge between the data sources (GitHub API) and 
the generators that create the output markdown files.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List, Any, Tuple

from ..api.github_client import GitHubClient
from ..api.currency_client import CurrencyClient
from .extractors import UNSPECIFIED, reward_options
from ..target_issue import is_proposal, target_status

logger = logging.getLogger(__name__)


def _case_insensitive_key(mapping: Dict[str, Any], key: str) -> str:
    """Return the existing key matching key case-insensitively, or key."""
    lowered = key.lower()
    return next((existing for existing in mapping if existing.lower() == lowered), key)


class BountyProcessor:
    """
    Processor for bounty data.
    Handles fetching and processing bounty information from GitHub.
    """

    def __init__(self, github_token: str, rates: Dict[str, float]):
        """
        Initialize the bounty processor.

        Args:
            github_token: GitHub API token
            rates: Dictionary of currency conversion rates
        """
        self.github_client = GitHubClient(github_token)
        self.currency_client = CurrencyClient()
        self.currency_client.rates = rates  # Use provided rates
        self.bounty_data = []
        self.project_totals = {}
        self.proposals = []

    def process_repositories(self, repos_to_query: List[Dict[str, str]]) -> None:
        """Read only target issues. GitHub's issues endpoint also returns PRs."""
        for repo in repos_to_query:
            owner, name = repo["owner"], repo["repo"]
            logger.info("Processing %s/%s...", owner, name)
            issues = self.github_client.get_repository_issues(owner, name)
            languages = None
            for issue in issues:
                if "pull_request" in issue or issue["state"] != "open":
                    continue
                status = target_status(issue)
                if status == "unconfirmed":
                    if is_proposal(issue):
                        self.proposals.append(issue)
                    continue
                if status in {"paid", "cancelled"}:
                    continue

                # Avoid a languages request for every repository without bounties.
                if languages is None:
                    languages = self.github_client.get_repository_languages(owner, name)
                self._process_issue(issue, owner, name, languages, status)

    def process_organizations(self, orgs_to_query: List[Dict[str, str]], repos_to_query: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        Process organizations to find repositories.

        Args:
            orgs_to_query: List of organization objects with 'org' key
            repos_to_query: Current list of repositories

        Returns:
            Updated list of repositories
        """
        repos = {}
        for repo in repos_to_query:
            repos.setdefault(f"{repo['owner']}/{repo['repo']}".lower(), repo)
        processed_orgs = set()

        for org_entry in orgs_to_query:
            org = org_entry['org']
            if org.lower() in processed_orgs:
                continue
            processed_orgs.add(org.lower())
            logger.info(f"Fetching repositories for organization: {org}")

            org_repos = self.github_client.get_organization_repos(org)
            for repo in org_repos:
                if repo.get("archived") or repo.get("private") or repo.get("disabled"):
                    logger.debug(f"Skipping inactive or private repository: {org}/{repo['name']}")
                    continue

                # Skip forks if they don't have issues
                if repo.get('fork', False) and not repo.get('has_issues', False):
                    logger.debug(f"Skipping fork without issues: {org}/{repo['name']}")
                    continue

                # Add to repos_to_query if not already there
                repo_id = f"{org}/{repo['name']}"
                repo_key = repo_id.lower()
                if repo_key not in repos:
                    logger.info(f"Adding repository from organization: {repo_id}")
                    repos[repo_key] = {"owner": org, "repo": repo['name']}

        return list(repos.values())

    def _process_issue(self, issue: Dict[str, Any], owner: str, repo: str,
                       languages: List[str], status: str) -> None:
        options = reward_options(issue)
        amount, currency = options[0] if len(options) == 1 else (UNSPECIFIED, UNSPECIFIED)
        value = self.currency_client.calculate_erg_value(amount, currency)
        references = self.github_client.get_issue_pr_references(owner, repo, issue["number"])
        self.bounty_data.append({
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "owner": owner,
            "repo": repo,
            "title": issue["title"],
            "url": issue["html_url"],
            "amount": amount,
            "reward_options": options,
            "value": value,
            "currency": currency,
            "primary_lang": languages[0] if languages else "Unknown",
            "secondary_lang": languages[1] if len(languages) > 1 else "None",
            "labels": [label["name"] for label in issue["labels"]],
            "issue_number": issue["number"],
            "creator": issue["user"]["login"],
            "status": status,
            "locked": issue.get("locked", False),
            "created_at": issue.get("created_at", ""),
            "updated_at": issue.get("updated_at", ""),
            "comments": issue.get("comments", 0),
            "assignees": [assignee["login"] for assignee in issue.get("assignees", [])],
            "pr_references": references,
        })
        project_key = _case_insensitive_key(self.project_totals, owner)
        totals = self.project_totals.setdefault(project_key, {"count": 0, "value": 0.0})
        totals["count"] += 1
        totals["value"] += value

    def get_bounty_data(self) -> List[Dict[str, Any]]:
        """
        Get the processed bounty data.

        Returns:
            List of bounty information dictionaries
        """
        return self.bounty_data

    def get_project_totals(self) -> Dict[str, Dict[str, Any]]:
        """
        Get the project totals.

        Returns:
            Dictionary of project totals
        """
        return self.project_totals

    def get_total_stats(self) -> Tuple[int, float]:
        """
        Get overall total statistics.

        Returns:
            Tuple of (total_bounties, total_value)
        """
        total_bounties = sum(project["count"] for project in self.project_totals.values())
        total_value = sum(project["value"] for project in self.project_totals.values())
        return total_bounties, total_value
