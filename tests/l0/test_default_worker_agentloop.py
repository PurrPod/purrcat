"""内置 default_worker 替代 default 图（SPEC-057 AC-7）。"""

from __future__ import annotations

from src.harness import graph_init
from src.harness.executor import DEFAULT_WORKER_NAME, resolve_executor
from src.utils import paradigm_api


def test_default_worker_template_mirrors_default_without_main_only_bits():
    text = paradigm_api.builtin_worker_text()

    assert "enable: worker" in text
    assert "@RULES" in text
    assert "@MEMORY" in text
    assert "@MEMO5" in text
    assert "@SYS" in text
    assert "@BUDGET" in text
    assert "chrome-devtools" in text
    assert "Memo" in text
    # 后台 Worker 用不了的：人格与 UI 可视化技能
    assert "@SOUL" not in text
    assert "purrcat-genui" not in text
    # 不再要求 Spec 工作流与 summary.txt 落盘
    assert "执行计划" not in text
    assert "执行进度" not in text
    assert "summary.txt" not in text


def test_ensure_builtin_worker_syncs_template(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))

    first = paradigm_api.ensure_builtin_worker_paradigm()
    path = tmp_path / f"{DEFAULT_WORKER_NAME}.yaml"
    assert path.is_file()

    # 内置 worker 由系统维护：用户改过的副本会被模板覆盖
    path.write_text("name: mine\nenable: worker\n", encoding="utf-8")
    paradigm_api.ensure_builtin_worker_paradigm()
    assert path.read_text(encoding="utf-8") == paradigm_api.builtin_worker_text()

    assert first == str(path)


def test_list_paradigms_can_include_workers(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    paradigm_api.ensure_builtin_worker_paradigm()

    chat_names = [item["name"] for item in paradigm_api.list_paradigms()]
    all_names = [
        item["name"] for item in paradigm_api.list_paradigms(include_workers=True)
    ]

    assert DEFAULT_WORKER_NAME not in chat_names
    assert "visual_worker" not in chat_names
    assert DEFAULT_WORKER_NAME in all_names
    assert "visual_worker" in all_names


def test_list_paradigms_exposes_yaml_description(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    # default 已由系统接管，描述来自随包模板
    (tmp_path / "coding.yaml").write_text(
        'name: coding\ndescription: "代码循环"\n', encoding="utf-8"
    )

    files = {item["name"]: item for item in paradigm_api.list_paradigms()}

    assert files["default"]["description"] == "default system loop"
    assert files["coding"]["description"] == "代码循环"


def test_worker_agentloop_is_hidden_from_chat_paradigm_list(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    (tmp_path / "default.yaml").write_text("name: default\n", encoding="utf-8")
    paradigm_api.ensure_builtin_worker_paradigm()

    names = [item["name"] for item in paradigm_api.list_paradigms()]

    assert names == ["default"]


def test_legacy_paradigm_yaml_is_removed_when_default_exists(tmp_path, monkeypatch):
    """旧版 PARADIGM.yaml 与 default.yaml 并存时应清理，不再作为独立 loop 出现。"""
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    (tmp_path / "default.yaml").write_text("name: default\n", encoding="utf-8")
    legacy = tmp_path / "PARADIGM.yaml"
    legacy.write_text("name: PARADIGM\n", encoding="utf-8")

    names = [item["name"] for item in paradigm_api.list_paradigms()]

    assert names == ["default"]
    assert not legacy.exists()


def test_worker_agentloop_cannot_be_selected_for_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    paradigm_api.ensure_builtin_worker_paradigm()

    try:
        paradigm_api.assert_chat_paradigm(DEFAULT_WORKER_NAME)
    except ValueError as e:
        assert DEFAULT_WORKER_NAME in str(e)
    else:  # pragma: no cover
        raise AssertionError("worker 范式不应允许作为聊天范式")
    # 普通范式不受影响
    paradigm_api.assert_chat_paradigm("default")


def test_worker_seed_resolves_as_default_executor(tmp_path, monkeypatch):
    monkeypatch.setattr("src.utils.config.PARADIGMS_DIR", str(tmp_path))
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))
    paradigm_api.ensure_builtin_worker_paradigm()

    resolved = resolve_executor(None)

    assert resolved["name"] == DEFAULT_WORKER_NAME
    assert resolved["kind"] == "worker"
    assert resolved["graph"]["name"] == DEFAULT_WORKER_NAME


def test_default_graph_is_no_longer_builtin():
    assert "default" not in graph_init.BUILTIN_GRAPH_NAMES
    assert "skill_eval" in graph_init.BUILTIN_GRAPH_NAMES
