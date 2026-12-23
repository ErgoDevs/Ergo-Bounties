import pytest
from requests.exceptions import RequestException

from src.api.github_client import GitHubClient


@pytest.mark.parametrize("data, expected", [
    ({"state": "closed"}, "closed"),
    ({"state": "open"}, "open"),
    ({"message": "Not Found"}, None),
    (None, None),
])
def test_get_issue_state(mocker, data, expected):
    client = GitHubClient("test")
    request = mocker.patch.object(client, "_make_json_request", return_value=(data, None))
    assert client.get_issue_state("fleet-sdk", "docs", 8) == expected
    request.assert_called_once_with("/repos/fleet-sdk/docs/issues/8")


def test_get_issue_state_on_request_failure(mocker):
    client = GitHubClient("test")
    mocker.patch.object(client, "_make_json_request", side_effect=RequestException("timeout"))
    assert client.get_issue_state("fleet-sdk", "docs", 8) is None
