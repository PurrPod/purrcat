import json
from pathlib import Path

from src.utils import app_update


def _reset_cache():
    app_update._cache.update({"at": 0.0, "repo": "", "data": None})


def test_parse_version_and_compare():
    assert app_update.parse_version("v1.2.3") == (1, 2, 3)
    assert app_update.parse_version("1.2") == (1, 2, 0)
    assert app_update.parse_version("1.2.3-beta.1") == (1, 2, 3)
    assert app_update.is_newer("v1.3.0", "1.2.0")
    assert not app_update.is_newer("1.2.0", "1.2.0")
    assert not app_update.is_newer("v1.1.9", "1.2.0")


def test_get_app_version_prefers_env(monkeypatch):
    monkeypatch.setenv("PURRCAT_APP_VERSION", "9.9.9")
    assert app_update.get_app_version() == "9.9.9"


def test_get_app_version_reads_package_json(monkeypatch):
    monkeypatch.delenv("PURRCAT_APP_VERSION", raising=False)
    package = Path(app_update.__file__).resolve().parents[2] / "package.json"
    expected = json.loads(package.read_text(encoding="utf-8"))["version"]
    assert app_update.get_app_version() == expected


def test_check_update_parses_latest_release(monkeypatch):
    _reset_cache()
    monkeypatch.setenv("PURRCAT_APP_VERSION", "1.2.0")
    monkeypatch.setattr(
        app_update,
        "_fetch_latest_release",
        lambda repo, timeout=8.0: (
            {
                "tag_name": "v1.3.0",
                "name": "PurrCat 1.3.0",
                "body": "release notes",
                "html_url": "https://github.com/PurrPod/purrcat/releases/tag/v1.3.0",
                "published_at": "2026-12-01T00:00:00Z",
            },
            "",
        ),
    )

    result = app_update.check_update(force=True)

    assert result["current"] == "1.2.0"
    assert result["latest"] == "1.3.0"
    assert result["has_update"] is True
    assert result["notes"] == "release notes"
    assert result["release_url"].endswith("/tag/v1.3.0")


def test_check_update_uses_cache(monkeypatch):
    _reset_cache()
    monkeypatch.setenv("PURRCAT_APP_VERSION", "1.2.0")
    calls = {"n": 0}

    def fake(repo, timeout=8.0):
        calls["n"] += 1
        return {"tag_name": "v1.2.0"}, ""

    monkeypatch.setattr(app_update, "_fetch_latest_release", fake)

    first = app_update.check_update(force=True)
    second = app_update.check_update()

    assert calls["n"] == 1
    assert first["has_update"] is False
    assert second["cached"] is True


def test_check_update_reports_network_error(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(
        app_update, "_fetch_latest_release", lambda repo, timeout=8.0: (None, "network")
    )

    result = app_update.check_update(force=True)

    assert result["has_update"] is False
    assert result["error"] == "network"
    assert result["release_url"].startswith("https://github.com/")
