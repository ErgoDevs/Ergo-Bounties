"""Exercise scheduled refreshes without a local claim, human approval here or GitHub writes."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from requests import RequestException

from src import bounty_finder
from src.api.currency_client import CurrencyClient
from src.api.github_client import GitHubClient
from src.tests import run_bounty_check


def test_proposal_to_payment_and_withdrawal(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text(run_bounty_check.README_PATH.read_text())
    monkeypatch.setattr(run_bounty_check, "README_PATH", readme)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "offline")
    config = tmp_path / "src" / "config"
    config.mkdir(parents=True)
    (config / "tracked_repos.json").write_text('[{"owner":"org","repo":"project"}]')
    (config / "tracked_orgs.json").write_text("[]")
    monkeypatch.setattr(CurrencyClient, "_fetch_spectrum_rates", lambda self: None)
    monkeypatch.setattr(CurrencyClient, "_fetch_gold_price", lambda self: None)
    monkeypatch.setattr(GitHubClient, "get_repository_languages", lambda *args: ["Python"])

    issue = {
        "number": 17, "state": "open", "html_url": "https://github.com/org/project/issues/17",
        "title": "[Bounty Proposal] Add tutorial", "labels": [], "user": {"login": "contributor"},
    }
    source = Mock(return_value=[issue])
    monkeypatch.setattr(GitHubClient, "get_repository_issues", source)
    references = {"open": [], "merged": []}
    monkeypatch.setattr(GitHubClient, "get_issue_pr_references", lambda *args: references)

    def refresh():
        bounty_finder.main()
        assert run_bounty_check.validate_output_files(Path("data"))
        assert not Path("submissions").exists()
        return Path("data/all.md").read_text()

    url = issue["html_url"]
    assert url not in refresh()
    assert url in Path("data/proposals.md").read_text()
    assert "Fallback rates used" in Path("data/currency_prices.md").read_text()
    assert "by_currency/sigusd.md" not in Path("data/currency_prices.md").read_text()

    issue["labels"] = [{"name": "B-200 ERG"}]
    assert f"[Ask to claim]({url}#issuecomment-new)" in refresh()
    assert url not in Path("data/proposals.md").read_text()
    assert "Open%20Bounties-1%2B" in readme.read_text()

    status_file = Path("data/status.md")
    valid = status_file.read_text()
    for invalid in (valid.replace("Generated on:", "Missing:"), valid.replace("(all.md) | 1 |", "(all.md) | 9 |")):
        status_file.write_text(invalid)
        assert not run_bounty_check.validate_output_files(Path("data"))
    status_file.write_text(valid)

    assert "**0 of 1** [unassigned issues]" in readme.read_text()
    references["open"] = [18]
    assert f"[Discuss]({url})" in refresh()
    assert "**1 of 1** [unassigned issues]" in readme.read_text()

    issue["assignees"] = [{"login": "sam"}]
    page = refresh()
    assert "Assigned" in page and "sam" in page and "/pull/18" in page
    assert "no unassigned issues" in readme.read_text()
    assert url not in Path("data/unassigned.md").read_text()

    references.update(open=[], merged=[18])
    issue["labels"].append({"name": "bounty:review"})
    page = refresh()
    assert "In review" in page and "possibly-resolved" in page
    assert url in Path("data/possibly-resolved.md").read_text()
    assert "**200.00 ERG**" in Path("data/summary.md").read_text()

    source.side_effect = RequestException("temporary failure")
    with pytest.raises(RequestException):
        bounty_finder.main()
    assert Path("data/all.md").read_text() == page
    source.side_effect = None

    issue["labels"][-1] = {"name": "bounty:approved"}
    assert "Approved" in refresh()
    issue["labels"][-1] = {"name": "bounty:paid"}
    assert url not in refresh()
    assert not Path("data/by_org/org.md").exists()
    assert "Open%20Bounties-0%2B" in readme.read_text()
    assert url not in Path("data/possibly-resolved.md").read_text()

    issue["labels"].pop()
    issue["state"] = "closed"
    assert url not in refresh()
    assert url not in Path("data/proposals.md").read_text()
