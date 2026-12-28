import json

import pytest

from src.core.config import BountyConfig


def test_config_loads_root_dotenv_token(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("github_token=local-token\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("github_token", raising=False)

    config = BountyConfig()

    assert config.github_token == "local-token"


def test_config_prefers_environment_token(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("GITHUB_TOKEN=file-token\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    monkeypatch.delenv("github_token", raising=False)

    config = BountyConfig()

    assert config.github_token == "env-token"


def test_load_json_config_requires_list(tmp_path, monkeypatch):
    config_dir = tmp_path / "src" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "tracked_repos.json").write_text(json.dumps({"owner": "org"}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "token")

    config = BountyConfig()

    with pytest.raises(ValueError, match="tracked_repos.json"):
        config.load_tracked_repos()


@pytest.mark.parametrize("content", ["{}", '[{"org": ""}]', "[null]", "[] trailing"])
def test_invalid_organization_input_cannot_silently_reduce_scan(tmp_path, monkeypatch, content):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    (tmp_path / "tracked_orgs.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        BountyConfig(tmp_path).load_tracked_orgs()
