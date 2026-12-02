"""Graph / AgentLoop 校验器的结构化结论（SPEC-013）。"""

from __future__ import annotations

import pytest

from src.evolve.agentloop.validator import (
    validate_agentloop_doc,
    validate_agentloop_file,
)
from src.evolve.graph.validator import validate_graph_doc, validate_graph_folder


def _graph_doc(**overrides):
    doc = {
        "name": "demo",
        "description": "demo graph",
        "nodes": [
            {"id": "in", "type": "task_input", "name": "输入"},
            {"id": "out", "type": "task_output", "name": "输出"},
        ],
        "edges": [{"source": "in", "target": "out"}],
    }
    doc.update(overrides)
    return doc


def test_graph_valid_doc_only_warns_on_missing_version():
    report = validate_graph_doc(_graph_doc(), expected_name="demo")
    assert report["ok"] is True
    assert report["errors"] == 0
    assert report["warnings"] == 1
    assert any(c["title"] == "声明 version" and not c["ok"] for c in report["checks"])


def test_graph_rejects_deprecated_node_type():
    doc = _graph_doc(
        nodes=[{"id": "bad", "type": "image_generator", "name": "旧节点"}],
        edges=[],
    )
    report = validate_graph_doc(doc)
    assert report["ok"] is False
    assert report["errors"] >= 1
    assert any("已废弃" in c["detail"] for c in report["checks"] if not c["ok"])


def test_graph_rejects_dangling_edge_target():
    doc = _graph_doc(edges=[{"source": "in", "target": "ghost"}])
    report = validate_graph_doc(doc)
    assert report["ok"] is False
    assert any(
        c["title"] == "所有边的 target 指向已定义节点" and not c["ok"]
        for c in report["checks"]
    )


def test_graph_non_object_doc_is_an_error():
    assert validate_graph_doc([])["errors"] == 1


def test_graph_missing_description_is_an_error():
    doc = _graph_doc()
    doc.pop("description")
    assert validate_graph_doc(doc)["ok"] is False


def test_graph_folder_missing_file_is_an_error(tmp_path):
    report = validate_graph_folder(str(tmp_path), expected_name="demo")
    assert report["ok"] is False
    assert report["errors"] == 1


def _agentloop_doc(**overrides):
    doc = {
        "name": "demo",
        "description": "demo loop",
        "hooks": {
            "on_build_system_prompt": [{"injection": {"content": "@RULES"}}],
        },
    }
    doc.update(overrides)
    return doc


def test_agentloop_valid_doc_is_green():
    report = validate_agentloop_doc(_agentloop_doc(), expected_name="demo")
    assert report["errors"] == 0
    assert report["warnings"] == 0
    assert report["ok"] is True
    assert any(c["title"] == "hooks 为非空映射" and c["ok"] for c in report["checks"])


def test_agentloop_top_level_path_is_warned():
    doc = _agentloop_doc(path="agent_vm")

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any("path" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_negative_loop_end_max_retry_is_error():
    doc = _agentloop_doc(loop_end_max_retry=-1)

    report = validate_agentloop_doc(doc)

    assert report["ok"] is False
    assert any(
        "loop_end_max_retry" in c["title"] and not c["ok"] for c in report["checks"]
    )


def test_agentloop_delay_and_interval_are_exclusive():
    doc = _agentloop_doc(
        hooks={
            "on_loop_epoch": [
                {"injection": {"content": "tick", "delay": 1, "interval": 3}}
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is False
    assert any("delay" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_max_count_outside_blocking_stage_is_warned():
    doc = _agentloop_doc(
        hooks={
            "on_build_system_prompt": [{"injection": {"content": "hi", "max_count": 2}}]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any("max_count" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_accepts_memo_and_budget_refs():
    doc = _agentloop_doc(
        hooks={"on_build_system_prompt": [{"injection": {"content": "@MEMO3 @BUDGET"}}]}
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 0


def test_agentloop_old_stage_name_is_warned_but_valid():
    doc = _agentloop_doc(hooks={"on_tool_calling": [{"injection": {"content": "hi"}}]})

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any("已改名" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_does_not_require_description_en():
    report = validate_agentloop_doc(_agentloop_doc(), expected_name="demo")
    assert not any("description-en" in c["title"] for c in report["checks"])


@pytest.mark.parametrize("enable", ["main", "worker", ["main", "worker"]])
def test_agentloop_enable_accepts_chat_and_worker(enable):
    report = validate_agentloop_doc(_agentloop_doc(enable=enable))
    assert report["ok"] is True
    assert report["warnings"] == 0


@pytest.mark.parametrize("enable", ["background", [], 1])
def test_agentloop_invalid_enable_is_error(enable):
    report = validate_agentloop_doc(_agentloop_doc(enable=enable))
    assert report["ok"] is False
    assert any(
        c["title"] == "enable 为 main / worker" and not c["ok"]
        for c in report["checks"]
    )


def test_agentloop_non_string_model_warns_only():
    report = validate_agentloop_doc(_agentloop_doc(model=123))
    assert report["ok"] is True
    assert report["warnings"] == 1


def test_agentloop_unknown_stage_and_action_are_errors():
    doc = _agentloop_doc(
        hooks={
            "unknown_stage": [],
            "on_loop_start": [{"bogus": {}}],
        }
    )
    report = validate_agentloop_doc(doc)
    assert report["ok"] is False
    assert report["errors"] == 2


def test_agentloop_tool_use_check_warns_on_non_native_tool():
    doc = _agentloop_doc(
        hooks={"on_tools_executed": [{"tool_use_check": {"name": "MCP"}}]}
    )
    report = validate_agentloop_doc(doc)
    warnings = [c for c in report["checks"] if not c["ok"] and c["level"] == "warn"]
    assert any("原生工具白名单" in c["title"] for c in warnings)


def test_agentloop_missing_file_is_an_error(tmp_path):
    report = validate_agentloop_file(str(tmp_path / "missing.yaml"))
    assert report["ok"] is False
    assert report["errors"] == 1


def test_agentloop_main_rejects_taskspace_reference():
    doc = _agentloop_doc(
        hooks={"on_loop_start": [{"injection": {"content": "@TASKSPACE/out"}}]}
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is False
    assert any(
        "@TASKSPACE" in c["title"] and not c["ok"] and c["level"] == "error"
        for c in report["checks"]
    )


def test_agentloop_worker_allows_taskspace_reference():
    doc = _agentloop_doc(
        enable="worker",
        hooks={"on_loop_start": [{"injection": {"content": "@TASKSPACE/out"}}]},
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert not any("@TASKSPACE" in c["title"] for c in report["checks"])


def test_agentloop_loop_end_check_requires_failed_prompt():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {"tool_use_check": {"name": "Memo", "successed_prompt": "只写成功提示"}}
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 2
    details = [c["detail"] for c in report["checks"] if not c["ok"]]
    assert any("failed_prompt" in d for d in details)
    assert any("successed_prompt" in d for d in details)


def test_agentloop_loop_end_check_with_failed_prompt_is_green():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {"tool_use_check": {"name": "Memo", "failed_prompt": "还没调用 Memo"}}
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 0


def test_agentloop_expect_is_deprecated():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "file_operation": {
                        "action": "exist_check",
                        "path": "agent_vm/draft.md",
                        "failed_prompt": "草稿还在",
                        "expect": "fail",
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any(
        "expect" in c["title"] and not c["ok"] and c["level"] == "warn"
        for c in report["checks"]
    )


def test_agentloop_file_operation_success_prompt_is_warned():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "file_operation": {
                        "action": "exist_check",
                        "path": "agent_vm/draft.md",
                        "successed_prompt": "草稿已存在",
                        "failed_prompt": "草稿还没写",
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any(
        "successed_prompt" in c["title"] and not c["ok"] for c in report["checks"]
    )


def test_agentloop_command_args_accepts_string_array():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "command_run": {
                        "command": "python",
                        "args": ["-c", "print('ok')"],
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 0


def test_agentloop_command_run_warns_on_removed_fields():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "command_run": {
                        "command": "python",
                        "return_log": True,
                        "failed_prompt": "x",
                        "successed_prompt": "y",
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    warnings = [c["title"] for c in report["checks"] if not c["ok"]]
    assert any("return_log" in title for title in warnings)
    assert any("failed_prompt" in title for title in warnings)
    assert any("successed_prompt" in title for title in warnings)


def test_agentloop_command_args_rejects_string():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "command_run": {
                        "command": "python",
                        "args": "-c 'print(1)'",
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is False
    assert any("args" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_check_max_count_accepts_non_negative_int():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "tool_use_check": {
                        "name": "Memo",
                        "failed_prompt": "还没调用 Memo",
                        "max_count": 2,
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 0


def test_agentloop_check_max_count_rejects_invalid_value():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "tool_use_check": {
                        "name": "Memo",
                        "failed_prompt": "x",
                        "max_count": -1,
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is False
    assert any("max_count" in c["title"] and not c["ok"] for c in report["checks"])


def test_agentloop_on_tools_executed_tool_use_check_only_prompts():
    doc = _agentloop_doc(
        hooks={
            "on_tools_executed": [
                {
                    "tool_use_check": {
                        "name": "Memo",
                        "successed_prompt": "已记录",
                        "failed_prompt": "还没用 Memo",
                        "max_count": 2,
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any("只注入使用提示" in c["title"] and not c["ok"] for c in report["checks"])
    assert not any("未写 failed_prompt" in c["detail"] for c in report["checks"])


def test_agentloop_on_tools_executed_tool_use_check_success_is_green():
    doc = _agentloop_doc(
        hooks={
            "on_tools_executed": [
                {"tool_use_check": {"name": "Memo", "successed_prompt": "已记录"}}
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert report["warnings"] == 0


def test_agentloop_on_loop_end_tool_use_check_success_prompt_is_warned():
    doc = _agentloop_doc(
        hooks={
            "on_loop_end": [
                {
                    "tool_use_check": {
                        "name": "Memo",
                        "successed_prompt": "已记录",
                        "failed_prompt": "先记录经验",
                    }
                }
            ]
        }
    )

    report = validate_agentloop_doc(doc)

    assert report["ok"] is True
    assert any("通过即静默放行" in c["title"] and not c["ok"] for c in report["checks"])
