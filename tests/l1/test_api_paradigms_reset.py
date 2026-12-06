"""默认 AgentLoop 模板单一来源、系统接管与固定项（SPEC-038 / SPEC-066）。"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.server.api import paradigms
from src.utils import initial, initial_templates, paradigm_api


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(paradigms.router)
    return TestClient(app)


def test_default_paradigm_template_is_single_repo_file() -> None:
    """SPEC-038：模板只保留 system_rules 一份，播种与兜底都读它。"""
    source = Path(initial_templates.PARADIGM_TEMPLATE_PATH).read_text(encoding="utf-8")

    assert initial_templates.DEFAULT_PARADIGM_YAML == source
    assert "exist_check" not in source


def test_reset_paradigm_restores_template(tmp_path, monkeypatch) -> None:
    """SPEC-038：恢复默认只覆盖 default.yaml，其它自定义 loop 保留。"""
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    target = tmp_path / "default.yaml"
    target.write_text("name: custom\n", encoding="utf-8")
    other = tmp_path / "coding.yaml"
    other.write_text("name: coding\n", encoding="utf-8")

    resp = _client().post("/api/paradigms/reset")

    assert resp.status_code == 200
    assert resp.json()["name"] == "default"
    assert target.read_text(encoding="utf-8") == initial.DEFAULT_PARADIGM_YAML
    assert other.read_text(encoding="utf-8") == "name: coding\n"


def test_ensure_default_paradigm_overwrites_drift(tmp_path, monkeypatch) -> None:
    """SPEC-066：default.yaml 由系统维护，启动时与模板不一致就覆盖。"""
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    target = tmp_path / "default.yaml"
    target.write_text("name: custom\n", encoding="utf-8")

    paradigm_api.ensure_default_paradigm()

    assert target.read_text(encoding="utf-8") == initial.DEFAULT_PARADIGM_YAML


def test_save_default_paradigm_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))

    with pytest.raises(ValueError, match="系统维护"):
        paradigm_api.save_paradigm("default", {"name": "custom"})


def test_list_paradigms_api_can_include_workers(tmp_path, monkeypatch) -> None:
    """插件管理需要看到 worker；聊天选择仍只列 main。"""
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    paradigm_api.ensure_builtin_worker_paradigm()

    chat_files = _client().get("/api/paradigms").json()["files"]
    all_files = _client().get("/api/paradigms?include_workers=true").json()["files"]

    chat_names = [f["name"] for f in chat_files]
    all_names = [f["name"] for f in all_files]
    assert "default_worker" not in chat_names
    assert "default_worker" in all_names
    assert "visual_worker" in all_names


def test_pin_paradigm_roundtrip(tmp_path, monkeypatch) -> None:
    """SPEC-066：固定项落盘，列表回传 pinned，新建会话优先读取。"""
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    (tmp_path / "coding.yaml").write_text("name: coding\n", encoding="utf-8")

    assert paradigm_api.set_pinned_paradigm("coding") == "coding"
    assert paradigm_api.get_pinned_paradigm() == "coding"

    pinned = [f for f in paradigm_api.list_paradigms() if f["pinned"]]
    assert [f["name"] for f in pinned] == ["coding"]

    assert paradigm_api.set_pinned_paradigm("") == ""
    assert paradigm_api.get_pinned_paradigm() == ""


def test_pin_default_clears_pin(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    (tmp_path / "coding.yaml").write_text("name: coding\n", encoding="utf-8")
    paradigm_api.set_pinned_paradigm("coding")

    assert paradigm_api.set_pinned_paradigm("default") == ""
    assert paradigm_api.get_pinned_paradigm() == ""
