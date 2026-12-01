"""UI 插件工厂：KernelUpgrade 建骨架时把开发手册拷进插件目录（SPEC-054）。"""

from __future__ import annotations

import json
from pathlib import Path

from src.evolve.ui_plugin import factory
from src.tool.kernelupgrade import upgrade


def test_create_ships_guide_into_plugin_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "UI_PLUGIN_DIR", str(tmp_path))

    note, plugin_dir = factory.ui_plugin_init("demo", "演示", "做一个面板")

    root = Path(plugin_dir)
    assert root == tmp_path / "demo"
    manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "demo"
    assert manifest["slot"]["area"] == "panel"
    assert (root / "index.html").is_file()

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/session.md" in skill_md
    assert "references/api.md" in skill_md
    assert "references/api-params.md" in skill_md
    assert "host.docker.internal" in skill_md
    assert "guide/" in skill_md
    assert "guide" in note and "SKILL.md" in note
    assert "做一个面板" in note and "panel" in note

    for name in (
        "api",
        "api-params",
        "session",
        "config",
        "files",
        "container",
        "plugin",
        "browser",
        "events",
    ):
        assert (guide / "references" / f"{name}.md").is_file()

    for library in ("minimalist",):
        library_dir = guide / "templates" / "libraries" / library
        assert (library_dir / "SKILL.md").is_file()
        assert (library_dir / "colors_and_type.css").is_file()
        assert (library_dir / "components" / "index.json").is_file()

    assert (guide / "templates" / "backend" / "server" / "server.js").is_file()


def test_create_refuses_existing_plugin_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "UI_PLUGIN_DIR", str(tmp_path))
    (tmp_path / "demo").mkdir()

    note, plugin_dir = factory.ui_plugin_init("demo")

    assert plugin_dir is None
    assert "已存在" in note


def test_upgrade_copies_guide_into_sandbox(tmp_path, monkeypatch):
    from src.server.api import webmin

    user = tmp_path / "user"
    sandbox = tmp_path / "sandbox"
    builtin = tmp_path / "builtin"
    plugin = user / "demo"
    plugin.mkdir(parents=True)
    (plugin / "plugin.json").write_text('{"id": "demo"}', encoding="utf-8")

    monkeypatch.setattr(webmin, "USER_PLUGIN_ROOT", str(user))
    monkeypatch.setattr(webmin, "SANDBOX_PLUGIN_ROOT", str(sandbox))
    monkeypatch.setattr(webmin, "BUILTIN_PLUGIN_ROOT", str(builtin))

    result = upgrade._upgrade_ui_plugin("demo")

    assert (sandbox / "demo" / "plugin.json").is_file()
    assert (sandbox / "demo" / "guide" / "SKILL.md").is_file()
    assert "SKILL.md" in json.dumps(result, ensure_ascii=False)
