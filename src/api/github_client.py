#!/usr/bin/env python3
"""
GitHub API Client Module

This module handles all interactions with the GitHub API, including fetching repositories,
issues, and language data. It implements rate limiting handling, error recovery, and
provides a clean interface for the rest of the application.

Primary interactions:
- Fetching organization repositories
- Fetching repository language information
- Fetching issues from repositories
"""

import logging
import re
from typing import List, Dict, Any, Optional

from requests import RequestException

from src.api.base_client import BaseClient

# Configure logging
logger = logging.getLogger(__name__)


class GitHubClient(BaseClient):
    """
    Client for interacting with the GitHub API.
    Handles authentication, rate limiting, and provides methods for common API operations.
    """

    def __init__(self, token: str, max_retries: int = 3, retry_delay: int = 5):
        """
        Initialize the GitHub API client.

        Args:
            token: GitHub API token for authentication
            max_retries: Maximum number of retries for failed requests
            retry_delay: Delay in seconds between retries
        """
        super().__init__(
            base_url="https://api.github.com",
            timeout=30,
            max_retries=max_retries,
            retry_delay=retry_delay,
        )
        self.token = token
        self.session.headers.update({"Authorization": f"token {token}"})

    def _fetch_paginated_data(self, url: str, item_type: str = "items") -> List[Dict[str, Any]]:
        """
        Helper method to fetch data from paginated GitHub API endpoints.

        Args:
            url: The initial API endpoint URL.
            item_type: A descriptive name for the items being fetched (for logging).

        Returns:
            A list containing all items fetched across all pages.
        """
        all_items = []
        current_url: Optional[str] = url
        page_num = 1
        seen = set()

        logger.debug(f"Fetching paginated {item_type} starting with URL: {current_url}")

        while current_url:
            # Never forward the authenticated session to a pagination host from a Link header.
            if not isinstance(current_url, str) or not (
                current_url.startswith(self.base_url + "/")
                or (current_url.startswith("/") and not current_url.startswith("//"))
            ):
                raise RequestException(f"Invalid pagination URL for {item_type}")
            absolute_url = self.base_url + current_url if current_url.startswith("/") else current_url
            if absolute_url in seen:
                raise RequestException(f"Repeated pagination URL for {item_type}")
            seen.add(absolute_url)
            data, links = self._make_json_request(current_url)
            if not isinstance(data, list):
                raise RequestException(f"Incomplete {item_type} response at {current_url}")
            all_items.extend(data)
            logger.debug("Page %d: Fetched %d %s", page_num, len(data), item_type)

            # Get the URL for the next page
            if not links or "next" not in links:
                break
            next_link = links["next"]
            if not isinstance(next_link, dict) or not next_link.get("url"):
                raise RequestException(f"Incomplete pagination for {item_type}")
            current_url = next_link["url"]
            page_num += 1

        logger.info(f"Finished fetching paginated {item_type}. Total items: {len(all_items)}")
        return all_items

    def get_organization_repos(self, org: str) -> List[Dict[str, Any]]:
        """
        Get all repositories for an organization.

        Args:
            org: Organization name

        Returns:
            List of repository objects
        """
        initial_url = f"/orgs/{org}/repos?per_page=100"
        return self._fetch_paginated_data(initial_url, item_type="repositories")

    def get_repository_languages(self, owner: str, repo: str) -> List[str]:
        """
        Get languages used in a repository, sorted by usage.

        Args:
            owner: Repository owner
            repo: Repository name

        Returns:
            List of languages (top 2 by usage)
        """
        url = f"/repos/{owner}/{repo}/languages"

        logger.debug(f"Fetching languages for repository: {owner}/{repo}")

        data, _ = self._make_json_request(url)
        if not data:
            return []
        if not isinstance(data, dict):
            logger.error("Expected language mapping but got %s for %s/%s", type(data), owner, repo)
            return []
        # Sort languages by bytes of code and get top 2 (or all if fewer than 2)
        sorted_languages = sorted(data.items(), key=lambda x: x[1], reverse=True)[:2]
        result = [lang[0] for lang in sorted_languages]

        logger.debug(f"Languages for {owner}/{repo}: {result}")
        return result

    def get_repository_issues(
        self, owner: str, repo: str, state: str = "open"
    ) -> List[Dict[str, Any]]:
        """
        Get issues from a repository.

        Args:
            owner: Repository owner
            repo: Repository name
            state: Issue state (open, closed, all)

        Returns:
            List of issue objects
        """
        initial_url = f"/repos/{owner}/{repo}/issues?state={state}&per_page=100"
        return self._fetch_paginated_data(initial_url, item_type=f"{state} issues")

    def get_issue_pr_references(
        self, owner: str, repo: str, number: int
    ) -> Optional[Dict[str, List[int]]]:
        """Read exact, same-repository cross-references, without a search per PR.

        None means the timeline could not be checked. An empty result means we
        checked every page and found no open or merged PR references.
        """
        path = f"/repos/{owner}/{repo}/issues/{number}/timeline?per_page=100"
        prefix = re.escape(f"https://github.com/{owner}/{repo}/pull/")
        references = {"open": set(), "merged": set()}
        try:
            events = self._fetch_paginated_data(path, item_type="timeline events")
        except RequestException:
            logger.warning("PR references unavailable for %s/%s#%s", owner, repo, number)
            return None
        for event in events:
            if event.get("event") != "cross-referenced":
                continue
            source = (event.get("source") or {}).get("issue") or {}
            pr = source.get("pull_request") or {}
            match = re.fullmatch(prefix + r"([1-9]\d*)", pr.get("html_url") or "", re.I)
            if not match:
                continue
            pr_number = int(match.group(1))
            if pr.get("merged_at"):
                references["merged"].add(pr_number)
            elif source.get("state") == "open":
                references["open"].add(pr_number)
        return {state: sorted(numbers) for state, numbers in references.items()}
