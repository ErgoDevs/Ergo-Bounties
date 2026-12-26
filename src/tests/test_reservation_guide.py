"""Check the guide's reservation and its transition to completed work offline."""

import json
import re
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock

from scripts.triage_submission_prs import validate_submission


def reservation():
    guide = Path(__file__).resolve().parents[2] / "docs" / "bounty-submission-guide.md"
    section = guide.read_text(encoding="utf-8").split("## Reserving a Bounty", 1)[1]
    example = re.search(r"```json\s*(.*?)\s*```", section.split("\n## ", 1)[0], re.S)
    assert example, "Missing reservation JSON example"
    data = json.loads(example.group(1))
    assert data["status"] == "in-progress"
    assert data["submission_date"] == data["work_link"] == ""
    date.fromisoformat(data["expected_completion"])
    data["expected_completion"] = (date.today() + timedelta(days=7)).isoformat()
    return data


def validate(data):
    gh = Mock()
    gh.request.return_value = {"user": {"login": "maintainer"}, "merged": True, "state": "closed"}
    pr = {"number": 1, "user": {"login": data["contributor"]}}
    issues, labels, *_ = validate_submission(gh, pr, "submissions/example-guide.json", data, {})
    return issues, labels


def test_reservation_with_date():
    data = reservation()
    data["submission_date"] = date.today().isoformat()
    assert validate(data) == ([], set())


def test_impossible_reservation_date_is_flagged():
    data = reservation()
    data["submission_date"] = "2026-02-30"
    issues, _ = validate(data)
    assert len(issues) == 1 and "submission_date" in issues[0]


def test_finished_work_requires_a_date_even_when_merged():
    data = reservation()
    data.update(status="awaiting-review", work_link="https://github.com/example/project/pull/43")
    issues, labels = validate(data)
    assert len(issues) == 1 and "submission_date" in issues[0]
    assert "invalid-submission" in labels and "ready-review" not in labels
    data["submission_date"] = date.today().isoformat()
    assert validate(data) == ([], {"ready-review"})
