"""
Unit tests for the BountyProcessor class.
"""

import pytest
import json
from unittest.mock import patch

# Assuming BountyProcessor is importable like this
# Adjust the import path if necessary based on your project structure
from src.core.processor import BountyProcessor
from src.api.github_client import GitHubClient
from src.api.currency_client import CurrencyClient


# Example fixture for BountyProcessor instance
@pytest.fixture
def mock_rates():
    """Provides mock currency rates."""
    return {"SigUSD": 1.0, "ERG": 1.0, "gGOLD": 50.0}

@pytest.fixture
def mock_github_client(mocker):
    """Provides a mocked GitHubClient."""
    client = mocker.MagicMock(spec=GitHubClient)
    client.get_repository_languages.return_value = ["Python", "JavaScript"]
    client.get_repository_issues.return_value = [] # Default to no issues
    client.get_organization_repos.return_value = [] # Default to no org repos
    client.get_issue_pr_references.return_value = {"open": [], "merged": []}
    return client

@pytest.fixture
def mock_currency_client(mocker, mock_rates):
    """Provides a mocked CurrencyClient."""
    client = mocker.MagicMock(spec=CurrencyClient)
    client.rates = mock_rates
    client.calculate_erg_value.side_effect = lambda amount, currency: float(amount) * mock_rates.get(currency, 0) if amount not in ["Not specified", "Ongoing"] else 0.0
    return client

@pytest.fixture
def processor(mock_github_client, mock_currency_client, mock_rates):
    """Provides a BountyProcessor instance with mocked dependencies."""
    # We patch the clients within the scope of the fixture/test
    with patch('src.core.processor.GitHubClient', return_value=mock_github_client), \
         patch('src.core.processor.CurrencyClient', return_value=mock_currency_client):
        # The token doesn't matter here as the client is mocked
        proc = BountyProcessor(github_token="mock_token", rates=mock_rates)
        # Ensure the mocked clients are attached if needed by tests
        proc.github_client = mock_github_client
        proc.currency_client = mock_currency_client
        return proc

# --- Test Cases ---

def test_processor_initialization(processor, mock_rates):
    """Test that the processor initializes correctly."""
    assert processor is not None
    assert processor.bounty_data == []
    assert processor.project_totals == {}
    assert processor.currency_client.rates == mock_rates
    assert processor.github_client is not None

def issue(number=123, **fields):
    return {
        "number": number, "title": "Reduce startup time", "state": "open",
        "labels": [{"name": "B-100 ERG"}], "user": {"login": "author"},
        "html_url": f"https://github.com/org/repo/issues/{number}",
        **fields,
    }


def test_upstream_decision_overrides_local_submissions(tmp_path, monkeypatch, mock_rates):
    monkeypatch.chdir(tmp_path)
    submissions = tmp_path / "submissions"
    submissions.mkdir()
    (submissions / "old.json").write_text(json.dumps({
        "status": "in-progress", "bounty_id": "org/repo#123",
        "contributor": "old", "wallet_address": "old",
    }))
    processor = BountyProcessor("token", mock_rates)
    with patch.object(processor, "github_client", autospec=True) as gh:
        gh.get_repository_languages.return_value = ["Python"]
        gh.get_repository_issues.return_value = [issue(), issue(124, assignees=[{"login": "sam"}])]
        gh.get_issue_pr_references.return_value = {"open": [210], "merged": [190]}
        processor.process_repositories([{"owner": "org", "repo": "repo"}])

    first, second = processor.get_bounty_data()
    assert first["status"] == "open"
    assert second["status"] == "assigned"
    assert second["assignees"] == ["sam"]
    assert first["pr_references"]["merged"] == [190]
    assert processor.get_total_stats() == (2, 200.0)


def test_discovery_excludes_unconfirmed_and_ended_rewards(processor, mock_github_client):
    proposal = issue(3, title="[Bounty Proposal] New tutorial", labels=[], body="Bounty: 1000 ERG")
    mock_github_client.get_repository_issues.return_value = [
        issue(1, state="closed"), issue(2, pull_request={}), proposal,
        issue(4, title="Bounty request", labels=[]),
        issue(5, labels=[{"name": "bounty"}, {"name": "bounty:paid"}]),
        issue(6, labels=[{"name": "bounty"}, {"name": "bounty:cancelled"}]),
        issue(7, labels=[{"name": "web-platform"}]),
    ]
    processor.process_repositories([{"owner": "org", "repo": "repo"}])
    assert processor.proposals == [proposal]
    assert processor.get_total_stats() == (0, 0.0)
    mock_github_client.get_repository_languages.assert_not_called()
    mock_github_client.get_issue_pr_references.assert_not_called()


@pytest.mark.parametrize("label, status", [
    ("Reserved", "in progress"), ("bounty:claimed", "in progress"),
    ("bounty:review", "in review"), ("bounty:approved", "approved"),
])
def test_maintainer_label_overrides_assignment(processor, mock_github_client, label, status):
    mock_github_client.get_repository_issues.return_value = [issue(
        title="[Bounty Proposal] Tutorial", assignees=[{"login": "sam"}],
        labels=[{"name": "500 RSN Bounty"}, {"name": label}],
    )]
    mock_github_client.get_issue_pr_references.return_value = None
    processor.process_repositories([{"owner": "org", "repo": "repo"}])
    assert processor.proposals == []
    assert processor.bounty_data[0]["status"] == status
    assert processor.bounty_data[0]["currency"] == "RSN"
    assert processor.bounty_data[0]["pr_references"] is None


def test_process_organizations_dedupes_case_insensitive(processor, mock_github_client):
    processor.github_client = mock_github_client
    mock_github_client.get_organization_repos.return_value = [
        {"name": "BenefactionPlatform-Ergo", "archived": False, "fork": False, "has_issues": True}
    ]

    repos = processor.process_organizations(
        [{"org": "stabilitynexus"}, {"org": "StabilityNexus"}],
        [{"owner": "StabilityNexus", "repo": "BenefactionPlatform-Ergo"},
         {"owner": "stabilitynexus", "repo": "benefactionplatform-ergo"}],
    )

    mock_github_client.get_organization_repos.assert_called_once_with("stabilitynexus")
    assert repos == [{"owner": "StabilityNexus", "repo": "BenefactionPlatform-Ergo"}]


def test_project_totals_merge_owner_case(processor):
    processor.project_totals["stabilitynexus"] = {"count": 1, "value": 0.0}

    processor.github_client.get_repository_issues.return_value = [issue()]
    processor.process_repositories([{"owner": "StabilityNexus", "repo": "BenefactionPlatform-Ergo"}])

    assert list(processor.project_totals) == ["stabilitynexus"]
    assert processor.project_totals["stabilitynexus"]["count"] == 2
    assert processor.project_totals["stabilitynexus"]["value"] == 100.0
