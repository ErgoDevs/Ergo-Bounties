from src.generators.main import (
    generate_bounty_discovery_files,
    generate_featured_bounties_file,
    generate_high_value_bounties_file,
    generate_main_file,
    generate_proposals_file,
)
from src.tests.run_bounty_check import directory_errors
from src.utils.markdown import generate_standard_bounty_table, upstream_status


def bounty(number=42, **changes):
    return {
        "title": "Fix [parser] | test", "owner": "org", "repo": "repo",
        "url": f"https://github.com/Org/Repo/issues/{number}", "issue_number": number,
        "primary_lang": "Python", "currency": "ERG", "amount": "2000", "status": "open",
        "labels": ["bounty"], "pr_references": {"open": [47], "merged": [45]},
        **changes,
    }


def test_all_views_route_to_target_and_preserve_merged_warnings(tmp_path):
    issue = bounty()
    args = [issue], {}, 1
    generate_main_file(*args, str(tmp_path))
    generate_high_value_bounties_file(*args, str(tmp_path))
    generate_featured_bounties_file(*args, 2000, str(tmp_path))
    generate_bounty_discovery_files(*args, str(tmp_path))
    for page in ("all", "unassigned", "possibly-resolved", "featured_bounties",
                 "high-value-bounties", "new-bounties", "recently-active"):
        content = (tmp_path / f"{page}.md").read_text()
        assert r"Fix \[parser\] \| test" in content
        assert f"[Discuss]({issue['url']})" in content
        assert "#issuecomment-new" not in content
        assert "possibly-resolved [#45](https://github.com/Org/Repo/pull/45)" in content
        assert "[#47](https://github.com/Org/Repo/pull/47)" in content
        assert "submissions/" not in content
        assert not directory_errors(content, primary=page == "all")


def test_assigned_work_is_visible_but_not_offered_as_unassigned(tmp_path):
    issue = bounty(status="assigned", assignees=["sam"], pr_references=None)
    table = generate_standard_bounty_table([issue], {})
    assert f"[Discuss]({issue['url']})" in table
    assert "sam" in table and "Assigned" in table and "PR history unavailable" in table
    assert "Ask to claim" not in table
    generate_bounty_discovery_files([issue], {}, 1, str(tmp_path))
    assert issue["url"] not in (tmp_path / "unassigned.md").read_text()
    assert issue["url"] not in (tmp_path / "possibly-resolved.md").read_text()


def test_open_existing_discussions_before_asking_to_claim():
    fresh = bounty(pr_references={"open": [], "merged": []}, comments=0)
    assert f"[Ask to claim]({fresh['url']}#issuecomment-new)" == upstream_status(fresh)
    for changes in ({"comments": 1}, {"pr_references": None}, {"pr_references": {"open": [3]}},
                    {"pr_references": {"merged": [2]}}, {"status": "in review"}, {"assignees": ["sam"]}):
        action = upstream_status(dict(fresh, **changes))
        assert f"[Discuss]({fresh['url']})" in action
        assert "#issuecomment-new" not in action


def test_unassigned_sorts_checked_issues_first_even_when_other_rewards_are_larger(tmp_path):
    checked = bounty(19, amount="10", pr_references={"open": [], "merged": []})
    rows = [bounty(20), bounty(21, pr_references=None), checked]
    generate_bounty_discovery_files(rows, {}, len(rows), str(tmp_path))
    page = (tmp_path / "unassigned.md").read_text()
    assert "**1 of 3** have no open or merged PR references" in page
    assert page.index(checked["url"]) < min(page.index(b["url"]) for b in rows[:2])
    assert page.count("Ask to claim") == 1


def test_claim_links_must_match_exact_issue_and_project():
    for url in ("https://github.com/other/repo/issues/42", "https://github.com/org/repo/pull/42",
                "https://github.com/org/repo/issues/421", "https://github.com/org/repo/issues/42) [test](bad"):
        assert upstream_status(bounty(url=url)) == "Check source"


def test_repeated_action_link_allowed_but_duplicate_listing_or_old_template_fails():
    table = generate_standard_bounty_table([bounty(), bounty(43)], {})
    assert not directory_errors(table, primary=True)
    assert directory_errors(table + table, primary=True)
    assert directory_errors(table.replace("Discuss", "Buy now"), primary=True)
    assert directory_errors("filename=submissions/claim.json")


def test_proposal_report_drops_previous_proposals(tmp_path):
    item = {"title": "[Bounty Proposal] Guide", "html_url": bounty()["url"], "number": 42}
    generate_proposals_file([item], tmp_path)
    path = tmp_path / "proposals.md"
    assert "[Org/Repo#42](https://github.com/Org/Repo/issues/42)" in path.read_text()
    generate_proposals_file([], tmp_path)
    assert item["html_url"] not in path.read_text()
