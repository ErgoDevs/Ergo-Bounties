import datetime as dt

import pytest

from src import refresh_status
from src.generators.main import generate_main_file


NOW = dt.datetime(2026, 12, 28, 14, 17, tzinfo=dt.timezone.utc)


def stamp(when):
    return f"<!-- Generated on: {when:%Y-%m-%d %H:%M:%S} -->"


def test_skip_only_after_a_successful_publication_today(tmp_path):
    main, status = tmp_path / "all.md", tmp_path / "status.md"
    assert refresh_status.refresh_due(tmp_path, NOW)
    today = stamp(NOW - dt.timedelta(hours=12))
    main.write_text(today)
    assert refresh_status.refresh_due(tmp_path, NOW)
    status.write_text(stamp(NOW))
    assert refresh_status.refresh_due(tmp_path, NOW)
    status.write_text(today)
    assert not refresh_status.refresh_due(tmp_path, NOW)
    for invalid in ("", "<!-- Generated on: bad -->", stamp(NOW + dt.timedelta(minutes=1)),
                    stamp(NOW - dt.timedelta(days=1))):
        main.write_text(invalid)
        status.write_text(invalid)
        assert refresh_status.refresh_due(tmp_path, NOW)


def test_status_separates_partial_evidence_from_claim_decisions(tmp_path):
    (tmp_path / "all.md").write_text(stamp(NOW))
    bounty = {"owner": "org", "repo": "project", "issue_number": 3, "status": "open",
              "url": "https://github.com/org/project/issues/3", "pr_references": None,
              "amount": "20", "currency": "SigUSD", "value": 0}
    other = dict(bounty, status="assigned", value=100, pr_references={"open": [3, 4], "merged": [1, 2]})
    refresh_status.write_report(tmp_path, 10, [bounty, other], 4)
    report = (tmp_path / "status.md").read_text()
    assert "(all.md) | 2 |" in report
    assert "(unassigned.md) | 1 |" in report
    assert "Unassigned issues with open or merged PR references | 0 |" in report
    assert "Issues with multiple open PR references | 1 |" in report
    assert "(possibly-resolved.md) | 1 |" in report
    assert "(proposals.md) | 4 |" in report
    assert "Issues with unavailable PR history | 1 |" in report
    assert "[org/project#3](https://github.com/org/project/issues/3)" in report
    assert "cover **1 of 2** issues" in report
    assert "20 SigUSD (no current ERG quote)" in report
    assert refresh_status.refresh_due(tmp_path, NOW)


def test_retry_only_when_upstream_data_can_be_recovered(tmp_path):
    (tmp_path / "all.md").write_text(stamp(NOW))
    terms = {"owner": "org", "repo": "repo", "issue_number": 1, "status": "open",
             "url": "https://github.com/org/repo/issues/1", "pr_references": {},
             "amount": "Not specified", "currency": "Not specified", "value": 0,
             "reward_options": (("50", "SigUSD"), ("500", "SigUSD"))}
    refresh_status.write_report(tmp_path, 1, [terms], 0)
    assert not refresh_status.refresh_due(tmp_path, NOW)
    assert "50 SigUSD / 500 SigUSD" in (tmp_path / "status.md").read_text()
    eur = dict(terms, currency="EUR", amount="100", reward_options=(("100", "EUR"),))
    refresh_status.write_report(tmp_path, 1, [eur], 0)
    assert not refresh_status.refresh_due(tmp_path, NOW)
    assert "no configured ERG quote" in (tmp_path / "status.md").read_text()
    for change in ({"pr_references": None}, {"amount": "100", "currency": "RSN", "reward_options": ()}):
        refresh_status.write_report(tmp_path, 1, [dict(terms, **change)], 0)
        assert refresh_status.refresh_due(tmp_path, NOW)
    refresh_status.write_report(tmp_path, 1, [terms], 0)
    assert not refresh_status.refresh_due(tmp_path, NOW)


def test_failed_page_write_stops_publication(tmp_path):
    (tmp_path / "all.md").mkdir()
    with pytest.raises(IsADirectoryError):
        generate_main_file([], {}, 0, str(tmp_path))


def test_missing_directory_stamp_stops_publication(tmp_path):
    with pytest.raises(ValueError, match="timestamp"):
        refresh_status.write_report(tmp_path, 0, [], 0)
