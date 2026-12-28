import base64
import datetime as dt
import io
import json
import re
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from scripts import triage_submission_prs as triage
from scripts import update_ops_issue as ops


PATH = "submissions/an example#1.json"
SHA = "a" * 40
PR = {
    "number": 125, "state": "open", "user": {"login": "ada"},
    "title": "Legacy reservation", "html_url": "https://github.com/org/directory/pull/125",
    "head": {"sha": SHA, "repo": {"full_name": "ada/fork"}},
}
FILE = {"filename": PATH, "raw_url": f"https://github.com/org/directory/raw/{SHA}/submissions%2Fclaim.json"}
DATA = {
    "contributor": "ada", "wallet_address": "example", "work_title": "Fix",
    "status": "in-progress", "bounty_value": 1, "payment_currency": "ERG",
    "bounty_id": "org/tool#7", "original_issue_link": "https://github.com/org/tool/issues/7",
    "work_link": "https://github.com/org/tool/pull/8",
}
TARGET = {
    "state": "open", "html_url": DATA["original_issue_link"], "user": {"login": "maintainer"},
    "assignees": [{"login": "ada"}], "labels": [{"name": "bounty"}],
}


def http_error(code):
    return HTTPError("https://github.com/", code, "unavailable", {}, None)


def response(raw, content_type="text/plain"):
    stream = io.BytesIO(raw)
    stream.headers = {"Content-Type": content_type}
    stream.status = 200
    return stream


def contents(data):
    return {"encoding": "base64", "content": base64.encodebytes(json.dumps(data).encode()).decode()}


@pytest.fixture
def gh(monkeypatch):
    monkeypatch.setattr(triage.time, "sleep", Mock())
    return Mock(repo="org/directory")


def test_raw_retry_succeeds_without_leaking_authorization(gh, monkeypatch):
    download = Mock(side_effect=[http_error(504), URLError("timeout"), response(b'{"a": 1}')])
    monkeypatch.setattr(triage, "urlopen", download)
    assert triage.read_submission(gh, PATH, SHA, FILE["raw_url"]) == ({"a": 1}, None)
    assert download.call_count == 3
    assert "Authorization" not in download.call_args.args[0].headers
    gh.request.assert_not_called()


def test_exact_fork_commit_fallback_and_get_retry(gh, monkeypatch):
    download = Mock(side_effect=[
        http_error(504), http_error(504), http_error(504), http_error(502),
        response(json.dumps(contents(DATA)).encode(), "application/json"),
    ])
    monkeypatch.setattr(triage, "urlopen", download)
    api = triage.GitHub("org/directory", "test")
    result = triage.submission_data_by_pr(api, [PR], {125: [FILE]})
    assert result[125][0]["data"] == DATA
    request = download.call_args.args[0]
    assert request.full_url == f"https://api.github.com/repos/ada/fork/contents/submissions/an%20example%231.json?ref={SHA}"
    assert request.get_header("Authorization") == "Bearer test"


@pytest.mark.parametrize("error", [http_error(403), http_error(404), TimeoutError(), ValueError()])
def test_download_failure_defers_all_actions_even_for_mixed_pr(gh, monkeypatch, error):
    monkeypatch.setattr(triage, "urlopen", Mock(side_effect=http_error(504)))
    gh.request.side_effect = error
    files = [FILE, {"filename": "code.py"}]
    entries = triage.submission_data_by_pr(gh, [PR], {125: files})[125]
    entries.append({"path": "submissions/invalid.json", "error": "cannot parse JSON: malformed"})
    result = triage.triage_pr(gh, PR, entries, {}, files)
    assert result["deferred"] and not result["labels"]
    assert "deferred" in triage.dashboard([result])
    assert not triage.should_close_invalid(result)
    assert not triage.should_close_stale(result, 0)
    gh.reset_mock()
    triage.apply_labels(gh, result)
    assert not gh.mock_calls


def test_api_encoding_error_is_not_a_json_finding(gh):
    gh.request.return_value = {"encoding": "base64", "content": "!"}
    with pytest.raises(triage.FetchError):
        triage.read_submission(gh, PATH, SHA)


@pytest.mark.parametrize("raw, expected", [(b"[]", ["invalid-submission"]), (b"{", ["invalid-json", "invalid-submission"])])
def test_bad_submission_payload_is_checked_after_download(gh, monkeypatch, raw, expected):
    monkeypatch.setattr(triage, "urlopen", Mock(return_value=response(raw)))
    entries = triage.submission_data_by_pr(gh, [PR], {125: [FILE]})[125]
    result = triage.triage_pr(gh, PR, entries, {}, [FILE])
    assert result["labels"] == expected
    assert not result["deferred"]


def test_ops_and_dashboard_ignore_infrastructure_prs_and_deletions(gh):
    gh.get_all.side_effect = [
        [PR, dict(PR, number=126), dict(PR, number=127)],
        [{"filename": PATH}], [{"filename": "scripts/tool.py"}], [{"filename": PATH, "status": "removed"}],
    ]
    gh.request.side_effect = [contents(DATA), TARGET, {"merged": False, "state": "open"}]
    results = triage.collect_results(gh)
    assert ops.collect_results is triage.collect_results
    assert [item["number"] for item in results] == [125]
    assert results[0]["labels"] == []
    rendered = triage.dashboard(results)
    assert f"[assigned]({DATA['original_issue_link']})" in rendered
    assert f"[unmerged]({DATA['work_link']})" in rendered
    assert "ada" in rendered
    assert "#126" not in rendered
    assert all(call.args[0] == "GET" for call in gh.request.call_args_list)


def test_no_approval_from_merge_or_self_reported_status(gh):
    data = dict(DATA, status="reviewed", submission_date="2026-01-01")
    gh.request.side_effect = [TARGET, {"merged": True, "state": "closed"}]
    result = triage.triage_pr(gh, PR, [{"path": PATH, "data": data}], {}, [FILE])
    assert "payment-ready" not in result["labels"]
    assert "approval not confirmed" in result["issues"][0]


def test_recovered_pr_can_clear_only_managed_invalid_labels(gh):
    gh.get_all.return_value = [{"name": "invalid-json"}, {"name": "invalid-submission"}, {"name": "project"}]
    triage.apply_labels(gh, {"number": 125, "labels": []})
    assert [call.args for call in gh.request.call_args_list] == [
        ("DELETE", "/repos/org/directory/issues/125/labels/invalid-json"),
        ("DELETE", "/repos/org/directory/issues/125/labels/invalid-submission"),
    ]


def test_recovered_claim_overlap_is_advisory(gh):
    gh.request.side_effect = [TARGET, {"merged": False, "state": "open"}]
    claims = triage.bounty_claims({204: [{"data": dict(DATA, bounty_id="tool#7")}]})
    result = triage.triage_pr(gh, PR, [{"path": PATH, "data": DATA}], claims, [FILE])
    assert result["labels"] == ["duplicate-bounty"]
    assert "#204" in result["issues"][0]
    assert not triage.should_close_invalid(result)


def test_separate_tutorials_can_reference_the_same_program_thread():
    original = dict(DATA, bounty_id="program-edu")
    other = dict(original, work_link="https://github.com/org/tool/pull/9")
    assert triage.claim_key(original) != triage.claim_key(other)
    assert triage.claim_key(original) == triage.claim_key(dict(original, bounty_id="program-edu-8"))


def test_invalid_payment_fields_are_not_malformed_json(gh):
    data = dict(DATA, status="paid", submission_date="2026-01-01", payment_date="2026-02-31", payment_tx_id=None)
    gh.request.side_effect = [TARGET, {"merged": True, "state": "closed"}]
    result = triage.triage_pr(gh, PR, [{"path": PATH, "data": data}], {}, [FILE])
    assert result["labels"] == ["invalid-submission"]
    assert len(result["issues"]) == 2


def test_no_retry_of_writes(gh, monkeypatch):
    send = Mock(side_effect=http_error(504))
    monkeypatch.setattr(triage, "urlopen", send)
    with pytest.raises(HTTPError):
        triage.GitHub(gh.repo, "test").request("POST", "/example", {})
    assert send.call_count == 1


def test_dry_run_suppresses_all_remote_actions(gh, monkeypatch, tmp_path):
    output = tmp_path / "dashboard.md"
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    monkeypatch.setattr(triage, "GitHub", Mock(return_value=gh))
    gh.get_all.side_effect = [[PR], [{"filename": PATH}]]
    gh.request.return_value = contents({})
    monkeypatch.setattr("sys.argv", [
        "triage", "--pr", "125", "--dry-run", "--apply-labels", "--comment",
        "--request-reviewer", "--close-invalid", "--close-stale", "--write-dashboard", str(output),
    ])
    assert triage.main() == 1
    assert "#125" in output.read_text()
    assert all(call.args[0] == "GET" for call in gh.request.call_args_list)


def test_ops_uses_generated_timestamp_instead_of_checkout_time(tmp_path):
    report = tmp_path / "all.md"
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)
    report.write_text(f"<!-- Generated on: {old:%Y-%m-%d %H:%M:%S} -->")
    assert 48 <= ops.file_age_hours(report) < 49


@pytest.mark.parametrize("args", [[], ["--dry-run"]])
def test_ops_report_cannot_create_or_edit_an_issue(gh, monkeypatch, capsys, args):
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    monkeypatch.setattr(ops, "GitHub", Mock(return_value=gh))
    monkeypatch.setattr(ops, "collect_results", Mock(return_value=[]))
    monkeypatch.setattr("sys.argv", ["ops", *args])
    assert ops.main() == 0
    assert "Open legacy submission PRs: 0" in capsys.readouterr().out
    gh.request.assert_not_called()


def test_archive_preserves_both_request_groups_and_upstream_links():
    index = (ops.ROOT / "submissions" / "triage.md").read_text(encoding="utf-8")
    first, earlier = index.split("## Earlier download incident")
    seen = set()
    for group, size in ((first, 30), (earlier, 22)):
        rows = [line for line in group.splitlines() if line.startswith("| [#")]
        assert len(rows) == size
        for row in rows:
            local, issue, work = re.findall(r"\]\((https://github\.com/[\w.-]+/[\w.-]+/(?:pull|issues)/\d+)\)", row)
            assert local.startswith("https://github.com/ErgoDevs/Ergo-Bounties/pull/")
            assert "/issues/" in issue and "/pull/" in work
            assert local not in seen
            seen.add(local)


def test_legacy_dashboard_cannot_overwrite_archive(monkeypatch, tmp_path, capsys):
    link = tmp_path / "link.md"
    link.symlink_to(ops.ROOT / "submissions" / "triage.md")
    monkeypatch.setattr("sys.argv", ["triage", "--write-dashboard", str(link)])
    assert triage.main() == 2
    assert "Preserve the legacy index" in capsys.readouterr().err
