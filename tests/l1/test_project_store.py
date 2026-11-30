"""项目存储：索引读写、文档库 git 仓库创建与非法 ID 防护。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.agent import project_store


@pytest.fixture
def store(tmp_path, monkeypatch):
    projects_dir = tmp_path / "projects"
    projects_dir.mkdir()
    memory_dir = tmp_path / "agent_vm" / "project_memory"
    memory_dir.mkdir(parents=True)
    monkeypatch.setattr(project_store, "PROJECT_MEMORY_DIR", str(memory_dir))
    monkeypatch.setattr(
        project_store, "PROJECT_INDEX_PATH", str(projects_dir / "index.json")
    )
    return project_store.ProjectStore


def test_create_list_get_and_delete_roundtrip(store):
    created = store.create_project("  测试项目  ")

    assert created["name"] == "测试项目"
    assert created["id"].startswith("project_")
    assert [item["id"] for item in store.list_projects()] == [created["id"]]
    assert store.get_project(created["id"])["name"] == "测试项目"

    repo = Path(store.repo_dir(created["id"]))
    readme = repo / "README.md"
    assert readme.is_file()
    readme_text = readme.read_text(encoding="utf-8")
    assert "测试项目" in readme_text
    assert "当前进度" in readme_text
    assert "当前状态" in readme_text
    assert "踩过的坑" in readme_text
    assert "经验" in readme_text
    assert "文档索引" in readme_text
    assert "200 行" in readme_text
    assert len(readme_text.splitlines()) <= project_store.README_MAX_LINES
    assert (repo / "notes").is_dir()
    assert (repo / "assets").is_dir()
    assert not (repo / "docs").exists()
    assert "assets/" in (repo / ".gitignore").read_text(encoding="utf-8")
    if shutil.which("git"):
        assert (repo / ".git").is_dir()

    assert store.delete_project(created["id"]) is True
    assert store.list_projects() == []
    assert not repo.exists()
    assert store.delete_project(created["id"]) is False


def test_update_project_name_and_timestamp(store):
    created = store.create_project("旧名字")

    updated = store.update_project(created["id"], name="新名字")

    assert updated["name"] == "新名字"
    assert updated["id"] == created["id"]
    assert store.update_project("project_missing", name="x") is None


def test_blank_names_are_rejected(store):
    with pytest.raises(ValueError):
        store.create_project("   ")
    created = store.create_project("有效")
    with pytest.raises(ValueError):
        store.update_project(created["id"], name="  ")


@pytest.mark.parametrize(
    "bad_id",
    ["", None, "project_", "../../etc", "project_../../x", "other_123"],
)
def test_invalid_ids_are_rejected_without_touching_disk(store, bad_id):
    assert store.get_project(bad_id) is None


def test_prompt_block_mentions_repo_and_git_workflow(store):
    created = store.create_project("项目A")

    block = store.prompt_block(created["id"])

    assert "项目A" in block
    assert store.repo_dir(created["id"]) in block
    assert "git log" in block
    assert "git diff" in block
    assert "200 行" in block
    assert "notes/" in block
    assert "assets/" in block
    assert "文档索引" in block


def test_prompt_block_warns_when_readme_too_long(store):
    created = store.create_project("项目B")
    readme = Path(store.repo_dir(created["id"])) / "README.md"
    readme.write_text("\n".join(["line"] * 201), encoding="utf-8")

    block = store.prompt_block(created["id"])

    assert "已有 201 行" in block
    assert "超过 200 行上限" in block


def test_corrupt_index_is_tolerated(store):
    index = Path(project_store.PROJECT_INDEX_PATH)
    index.write_text("{ not json", encoding="utf-8")

    assert store.list_projects() == []
    assert store.get_project("project_abc") is None


def test_non_dict_index_entries_are_ignored(store):
    index = Path(project_store.PROJECT_INDEX_PATH)
    index.write_text(json.dumps({"projects": ["x", 1, None]}), encoding="utf-8")

    assert store.list_projects() == []
