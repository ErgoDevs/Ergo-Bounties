from unittest.mock import Mock

import pytest
import requests

from src.api.github_client import GitHubClient


def reference(number, *, state="open", merged=False, repo="ergoplatform/ergo"):
    return {
        "event": "cross-referenced",
        "source": {"issue": {
            "state": state,
            "pull_request": {
                "html_url": f"https://github.com/{repo}/pull/{number}",
                "merged_at": "2022-01-01T00:00:00Z" if merged else None,
            },
        }},
    }


def test_timeline_includes_only_same_project_open_and_merged_prs():
    gh = GitHubClient("token")
    first = reference(1887, state="closed", merged=True)
    gh._make_json_request = Mock(side_effect=[
        ([first, reference(1, state="closed"), reference(2, repo="other/ergo", merged=True),
          {"event": "commented"}, {"event": "cross-referenced", "source": {"issue": {}}}],
         {"next": {"url": "/page-2"}}),
        ([reference(2930), first, reference(1890, state="closed", merged=True, repo="ErgoPlatform/Ergo")], {}),
    ])

    assert gh.get_issue_pr_references("ergoplatform", "ergo", 1885) == {
        "open": [2930], "merged": [1887, 1890],
    }
    assert gh._make_json_request.call_args_list[0].args == (
        "/repos/ergoplatform/ergo/issues/1885/timeline?per_page=100",
    )
    gh._make_json_request.assert_called_with("/page-2")


def test_partial_issue_list_stops_publication():
    gh = GitHubClient("token")
    gh._make_json_request = Mock(side_effect=[
        ([{"number": 42}], {"next": {"url": "/page-2"}}), (None, None),
    ])
    with pytest.raises(requests.RequestException, match="Incomplete open issues"):
        gh.get_repository_issues("org", "repo")


def test_incomplete_timeline_is_distinct_from_no_references():
    gh = GitHubClient("token")
    gh._make_json_request = Mock(side_effect=[
        ([], {}), ([], {"next": {"url": "/page-2"}}), requests.RequestException("timeout"), (None, None),
    ])
    assert gh.get_issue_pr_references("org", "repo", 1) == {"open": [], "merged": []}
    assert gh.get_issue_pr_references("org", "repo", 2) is None
    assert gh.get_issue_pr_references("org", "repo", 3) is None


@pytest.mark.parametrize("next_url", [
    "https://example.com/page", "http://api.github.com/a", "//example.com/b", "",
    "https://api.github.com/repos/org/repo/issues?state=open&per_page=100",
])
def test_invalid_or_looping_pagination_fails_before_following(next_url):
    gh = GitHubClient("offline")
    gh._make_json_request = Mock(return_value=([{"number": 123}], {"next": {"url": next_url}}))
    with pytest.raises(requests.RequestException, match="pagination"):
        gh.get_repository_issues("org", "repo")
    gh._make_json_request.assert_called_once()


def test_retry_short_delay_but_never_sleep_through_long_limit(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("src.api.base_client.time.sleep", sleep)
    gh = GitHubClient("offline")
    gh.session.request = Mock(side_effect=[
        Mock(status_code=429, headers={"Retry-After": "2"}),
        Mock(status_code=403, headers={"X-RateLimit-Remaining": "0", "Retry-After": "3600"}),
    ])
    with pytest.raises(requests.RequestException, match="rate limit"):
        gh.get_repository_issues("org", "repo")
    sleep.assert_called_once_with(2)
    assert gh.session.request.call_count == 2


def test_last_rate_limited_attempt_never_looks_like_empty_results(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("src.api.base_client.time.sleep", sleep)
    gh = GitHubClient("offline", max_retries=1)
    gh.session.request = Mock(return_value=Mock(status_code=429, headers={"Retry-After": "invalid"}))
    with pytest.raises(requests.RequestException, match="rate limit"):
        gh.get_repository_issues("org", "repo")
    sleep.assert_not_called()
