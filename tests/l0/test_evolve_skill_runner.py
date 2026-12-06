"""Skill 串行测试流水线（SPEC-060）：l0 格式校验 → l1 Trigger → l2 CLI → l3 skill-eval。

锁定 stage JSON 命名、串行短路、迭代目录位置与合并行为。
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from src.evolve.skill import factory, l0, runner

VALID_SKILL_MD = "---\nname: demo\ndescription: 演示技能\n---\n\n## 步骤\n\n执行。\n"


def _prepare(tmp_path, triggers=None, cases=None, skill_md=None):
    workplace = tmp_path / "skill_workplace" / "wid"
    skill_dir = workplace / "demo"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        skill_md if skill_md is not None else VALID_SKILL_MD, encoding="utf-8"
    )
    payload = {}
    if triggers is not None:
        payload["triggers"] = triggers
    if cases is not None:
        payload["evals"] = cases
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return workplace, skill_dir


def _fake_searcher_module(responses):
    class _FakeSearcher:
        def __init__(self):
            pass

        def simulate_trigger(self, query, skill):
            item = responses[query]
            if isinstance(item, Exception):
                raise item
            return item

    module = types.ModuleType("src.tool.search.skill_search")
    module.SkillSearcher = _FakeSearcher
    return module


def _monkeypatch_env(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(runner, "_has_skill_eval_graph", lambda: True)
    monkeypatch.setattr(runner, "_docker_ready", lambda: (True, ""))


def _write_registry(skill_dir, entries):
    scripts = skill_dir / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "tools.json").write_text(
        json.dumps({"schema_version": 1, "tools": entries}, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_tool(skill_dir, name, body):
    scripts = skill_dir / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / name).write_text(body, encoding="utf-8")
    _write_registry(skill_dir, [name])


def test_l0_accepts_valid_skill_md():
    result = l0.validate_skill_md_from_text("demo", "demo", VALID_SKILL_MD)

    assert result["passed"] is True
    assert result["metrics"]["description_length"] == len("演示技能")
    assert result["metrics"]["lines"] == len(VALID_SKILL_MD.splitlines())
    assert result["metrics"]["tokens"] > 0
    assert all(check["ok"] for check in result["checks"])


@pytest.mark.parametrize(
    "text, failed_id",
    [
        ("no frontmatter", "frontmatter"),
        ("---\nname: demo\n---\n正文", "description_present"),
        ("---\ndescription: 演示\n---\n正文", "name_present"),
        (
            "---\nname: Demo Skill\ndescription: 演示\n---\n正文",
            "name_format",
        ),
        (
            "---\nname: other\ndescription: 演示\n---\n正文",
            "name_matches_dir",
        ),
        (
            "---\nname: demo\ndescription: " + "字" * 201 + "\n---\n正文",
            "description_length",
        ),
        (
            "---\nname: demo\ndescription: 演示\n---\n" + "行\n" * 501,
            "skill_md_lines",
        ),
    ],
)
def test_l0_rejects_invalid_skill_md(text, failed_id):
    result = l0.validate_skill_md_from_text("demo", "demo", text)

    assert result["passed"] is False
    by_id = {check["id"]: check for check in result["checks"]}
    assert by_id[failed_id]["ok"] is False


def test_l0_rejects_over_token_limit(monkeypatch):
    monkeypatch.setattr(l0, "count_tokens", lambda _text: 6000)

    result = l0.validate_skill_md_from_text("demo", "demo", VALID_SKILL_MD)

    assert result["passed"] is False
    by_id = {check["id"]: check for check in result["checks"]}
    assert by_id["skill_md_tokens"]["ok"] is False


def test_l1_requires_all_trigger_cases_to_match(tmp_path, monkeypatch):
    workplace, skill_dir = _prepare(
        tmp_path,
        triggers=[
            {"query": "q-hit", "should_trigger": True},
            {"query": "q-miss", "should_trigger": True},
            {"query": "q-negative", "should_trigger": False},
        ],
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []},
        "q-miss": {
            "is_triggered": False,
            "rank": None,
            "score": 0.2,
            "competitors": [],
        },
        "q-negative": {
            "is_triggered": False,
            "rank": None,
            "score": 0.1,
            "competitors": [],
        },
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_l3(*args, **kwargs):
        raise AssertionError("l1 未全部通过时不应运行 l3")

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] == "l1"
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    assert (iteration_dir / "l0.json").is_file()
    l1 = json.loads((iteration_dir / "l1.json").read_text(encoding="utf-8"))
    assert l1["passed"] is False
    assert (l1["summary"]["total"], l1["summary"]["passed"]) == (3, 2)
    assert not (iteration_dir / "l3.json").exists()
    assert not (iteration_dir / "report.html").exists()


def test_l1_negative_trigger_is_warning_and_continues_to_l3(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[
            {"query": "q-hit", "should_trigger": True},
            {"query": "q-negative", "should_trigger": False},
        ],
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []},
        "q-negative": {
            "is_triggered": True,
            "rank": 2,
            "score": 0.7,
            "competitors": [],
        },
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)
    called = {}

    async def fake_l3(workplace_id, skill_name, iteration_dir, iteration_idx):
        called["ran"] = True
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    assert called.get("ran") is True
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l1 = json.loads((iteration_dir / "l1.json").read_text(encoding="utf-8"))
    assert l1["passed"] is True
    assert l1["summary"]["failed"] == 0
    assert l1["summary"]["warnings"] == 1
    by_query = {c["query"]: c for c in l1["cases"]}
    assert by_query["q-negative"]["status"] == "warn"


def test_l2_skips_and_continues_when_no_scripts(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_l3(*args, **kwargs):
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l2 = json.loads((iteration_dir / "l2.json").read_text(encoding="utf-8"))
    assert l2["passed"] is True
    assert l2["skipped"] is True
    assert l2["provided"] is False
    assert l2["tools"] == []


def test_l2_passes_registered_help_tool(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    _write_tool(
        skill_dir,
        "render.py",
        """import sys
if "--help" in sys.argv:
    print("usage: render.py --input <path> --output <path>")
    print("")
    print("options:")
    print("  --input   输入路径")
    print("  --output  输出路径")
    raise SystemExit(0)
raise SystemExit(2)
""",
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_l3(*args, **kwargs):
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l2 = json.loads((iteration_dir / "l2.json").read_text(encoding="utf-8"))
    assert l2["passed"] is True
    assert l2["summary"] == {"total": 1, "passed": 1, "failed": 0}
    tool = l2["tools"][0]
    assert tool["name"] == "render"
    assert tool["describe_mode"] == "help"
    assert tool["schema_ok"] is True
    assert any("--input" in param for param in tool["params"])


def test_l2_help_without_params_is_warning_not_failure(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    _write_tool(
        skill_dir,
        "minimal.py",
        """import sys
if "--help" in sys.argv:
    print("usage: minimal.py")
    raise SystemExit(0)
raise SystemExit(2)
""",
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_l3(*args, **kwargs):
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l2 = json.loads((iteration_dir / "l2.json").read_text(encoding="utf-8"))
    assert l2["passed"] is True
    tool = l2["tools"][0]
    assert tool["describe_ok"] is True
    assert tool["schema_ok"] is False
    assert any("参数" in warning for warning in tool["warnings"])


def test_l2_help_failure_stops_before_l3(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    _write_tool(
        skill_dir,
        "broken.py",
        """import sys
raise SystemExit(2)
""",
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)
    called = {}

    async def fake_l3(*args, **kwargs):
        called["ran"] = True
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] == "l2"
    assert called == {}
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l2 = json.loads((iteration_dir / "l2.json").read_text(encoding="utf-8"))
    assert l2["passed"] is False
    assert "--help" in l2["issues"][0]
    assert not (iteration_dir / "l3.json").exists()


def test_l2_failure_stops_before_l3(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    _write_registry(skill_dir, ["missing.py"])
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)
    called = {}

    async def fake_l3(*args, **kwargs):
        called["ran"] = True
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] == "l2"
    assert called == {}
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l2 = json.loads((iteration_dir / "l2.json").read_text(encoding="utf-8"))
    assert l2["passed"] is False
    assert "脚本文件不存在" in l2["issues"][0]
    assert not (iteration_dir / "l3.json").exists()


def test_l0_failure_stops_before_l1(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path, skill_md="---\nname: Demo\ndescription: 演示\n---\n正文"
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] == "l0"
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    assert (iteration_dir / "l0.json").is_file()
    assert not (iteration_dir / "l1.json").exists()
    assert not (iteration_dir / "l3.json").exists()


def test_l3_runs_after_l0_and_l1_and_writes_single_json(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q-hit", "should_trigger": True}],
        cases=[{"id": "basic", "prompt": "做点事"}],
    )
    responses = {
        "q-hit": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_case(case, *args):
        return {
            "case_id": case["id"],
            "pass": True,
            "time_seconds": 1.5,
            "tokens": 42,
            "reason": "断言全部通过",
            "grading": {"summary": {"passed": 1, "total": 1}},
        }

    monkeypatch.setattr(runner, "_run_single_eval_case", fake_case)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    assert (iteration_dir / "l0.json").is_file()
    assert (iteration_dir / "l1.json").is_file()
    l3 = json.loads((iteration_dir / "l3.json").read_text(encoding="utf-8"))
    assert l3["stage"] == "l3"
    assert l3["status"] == "completed"
    assert l3["cases"][0]["case_id"] == "basic"
    assert l3["summary"]["with_skill"]["tokens"]["mean"] == 42.0
    assert "passed" not in l3
    for obsolete in (
        "report.html",
        "trigger_result.json",
        "eval_result.json",
        "benchmark.json",
    ):
        assert not (iteration_dir / obsolete).exists()


def test_iterations_are_allocated_under_skill_evals(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q", "should_trigger": True}],
        cases=[],
    )
    responses = {
        "q": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)

    async def fake_l3(*args, **kwargs):
        return {"stage": "l3", "status": "skipped"}

    monkeypatch.setattr(runner, "_run_l3", fake_l3)

    runner.run_skill_pipeline("wid", "demo")
    runner.run_skill_pipeline("wid", "demo")

    iterations = skill_dir / "evals" / "iterations"
    assert (iterations / "iteration-1").is_dir()
    assert (iterations / "iteration-2").is_dir()


def test_skill_l3_skips_when_graph_missing(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    responses = {
        "q": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    monkeypatch.setattr(runner, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(runner, "_has_skill_eval_graph", lambda: False)

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l3 = json.loads((iteration_dir / "l3.json").read_text(encoding="utf-8"))
    assert l3["status"] == "skipped"
    assert "skill_eval" in l3["reason"]


def test_skill_l3_skips_when_docker_unavailable(tmp_path, monkeypatch):
    _, skill_dir = _prepare(
        tmp_path,
        triggers=[{"query": "q", "should_trigger": True}],
        cases=[{"id": "basic"}],
    )
    responses = {
        "q": {"is_triggered": True, "rank": 1, "score": 0.9, "competitors": []}
    }
    monkeypatch.setitem(
        sys.modules, "src.tool.search.skill_search", _fake_searcher_module(responses)
    )
    _monkeypatch_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        runner, "_docker_ready", lambda: (False, "Docker daemon 未启动")
    )

    result = runner.run_skill_pipeline("wid", "demo")

    assert result["stopped_at"] is None
    iteration_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    l3 = json.loads((iteration_dir / "l3.json").read_text(encoding="utf-8"))
    assert l3["status"] == "skipped"
    assert "Docker" in l3["reason"]


def test_skill_eval_graph_has_three_agents_and_deliverable_checks():
    graph_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "harness"
        / "graph_templates"
        / "skill_eval"
        / "graph.json"
    )
    graph = json.loads(graph_path.read_text(encoding="utf-8"))

    agents = {n["id"]: n for n in graph["nodes"] if n["type"] == "agent_loop"}
    assert set(agents) == {"nd_agent_exec", "nd_agent_review", "nd_agent_eval"}
    for config in (node["config"] for node in agents.values()):
        assert "export_trace" not in config
        assert "summary_file" not in config

    agentloops = {
        n["id"]: n["config"]["value"]
        for n in graph["nodes"]
        if n["type"] == "string" and n["id"].startswith("string_tpl_agentloop")
    }
    assert set(agentloops) == {
        "string_tpl_agentloop_exec",
        "string_tpl_agentloop_review",
        "string_tpl_agentloop_eval",
    }
    for value in agentloops.values():
        assert "file_operation" in value
        assert "exist_check" in value
        assert "command_run" not in value
    assert "iteration-{{iteration}}" in agentloops["string_tpl_agentloop_review"]
    assert "iteration-{{iteration}}" in agentloops["string_tpl_agentloop_eval"]

    assert {"remark", "iteration", "skill_dir"} <= set(graph["global_schema"])
    assert "trace.md" in agentloops["string_tpl_agentloop_eval"]
    assert "trace_extract" not in " ".join(agentloops.values())


def test_merge_copies_iterations_into_formal_skill(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "SKILL_DIR", str(tmp_path / "skills"))
    monkeypatch.setattr(factory.subprocess, "run", lambda *args, **kwargs: None)
    calls = []
    monkeypatch.setattr(
        "src.tool.search.skill_search.reload_skill_index",
        lambda: calls.append("reload"),
    )
    monkeypatch.setattr(
        "src.tool.search.skill_search.rebuild_skill_vectors_async",
        lambda: calls.append("vectors"),
    )
    workplace = tmp_path / "skill_workplace" / "wid"
    source = workplace / "demo"
    iteration = source / "evals" / "iterations" / "iteration-1"
    iteration.mkdir(parents=True)
    (source / "SKILL.md").write_text(VALID_SKILL_MD, encoding="utf-8")
    (iteration / "l0.json").write_text("{}", encoding="utf-8")

    result = factory.skill_request_handle(str(workplace), "demo", True)

    merged = tmp_path / "skills" / "demo" / "evals" / "iterations" / "iteration-1"
    assert (merged / "l0.json").is_file()
    assert calls == ["reload", "vectors"]
    assert "无需重启" in result


def test_skill_merge_blocked_while_eval_running(tmp_path, monkeypatch):
    """skill-eval 运行中：skill_request_handle 报错且不动正式目录。"""
    monkeypatch.setattr(factory, "SKILL_DIR", str(tmp_path / "skills"))
    monkeypatch.setattr(factory, "is_skill_test_running", lambda wid: True)
    workplace = tmp_path / "skill_workplace" / "wid"
    (workplace / "demo").mkdir(parents=True)
    (workplace / "demo" / "SKILL.md").write_text(VALID_SKILL_MD, encoding="utf-8")

    with pytest.raises(RuntimeError):
        factory.skill_request_handle(str(workplace), "demo", True)

    assert not (tmp_path / "skills" / "demo").exists()


def test_factory_writes_trace_to_skill_and_no_goal(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "AGENT_VM_DIR", str(tmp_path / "vm"))
    monkeypatch.setattr(factory, "SKILL_DIR", str(tmp_path / "skills"))

    note, workplace_id = factory.skill_improve_init("demo", False, "演示目标")

    root = tmp_path / "vm" / "skill_workplace" / workplace_id
    trace = json.loads(
        (root / "demo" / "evals" / "trace_to_skill.json").read_text(encoding="utf-8")
    )
    assert trace["goal"] == "演示目标"
    assert not (root / "GOAL.md").exists()
    assert (root / "GUIDE.md").is_file()
    assert "trace_to_skill.json" in note


def test_l3_text_reports_review_and_requires_reading_advice():
    """l3 完成通知要带审查摘要，并明确要求先读报告建议再合并。"""
    from src.evolve.skill import evaluator

    result = {
        "iteration": 1,
        "iteration_dir": "/tmp/skill/evals/iterations/iteration-1",
        "l3": {
            "status": "completed",
            "cases_total": 2,
            "cases_passed": 2,
            "summary": {
                "with_skill": {
                    "pass_rate": {"mean": 1.0},
                    "tokens": {"mean": 1200},
                    "time_seconds": {"mean": 3.5},
                }
            },
            "cases": [
                {
                    "skill_review": {
                        "overall_score": 7.5,
                        "issues": ["补适用边界", "补 request.json 样例"],
                    },
                    "judge": {
                        "task_success": True,
                        "issues": ["文档参数未覆盖"],
                        "tool_usability": {
                            "checked": True,
                            "tools": [
                                {
                                    "name": "scripts/ingest.py",
                                    "used": True,
                                    "worked": True,
                                },
                                {
                                    "name": "scripts/render.py",
                                    "used": True,
                                    "worked": False,
                                },
                            ],
                            "issues": ["--json 空转"],
                        },
                    },
                }
            ],
        },
    }

    text = evaluator._l3_text("demo", result)

    assert "用例 2/2 通过" in text
    assert "7.5/10" in text
    assert "工具使用：2/2 个被调用" in text
    assert "异常：scripts/render.py" in text
    assert "补适用边界" in text
    assert "先读报告" in text
    assert "不等于没有质量问题" in text


def test_l3_text_flags_tool_schema_mismatch():
    """裁判用了错误字段名时，通知必须明确报告，而不是猜字段或静默忽略。"""
    from src.evolve.skill import evaluator

    result = {
        "iteration": 1,
        "iteration_dir": "/tmp/skill/evals/iterations/iteration-1",
        "l3": {
            "status": "completed",
            "cases_total": 1,
            "cases_passed": 1,
            "summary": {"with_skill": {"pass_rate": {"mean": 1.0}}},
            "cases": [
                {
                    "skill_review": {},
                    "judge": {
                        "tool_usability": {
                            "checked": True,
                            "tools": [
                                {
                                    "name": "scripts/ingest.py",
                                    "called": True,
                                    "usable": True,
                                }
                            ],
                        }
                    },
                }
            ],
        },
    }

    text = evaluator._l3_text("demo", result)

    assert "缺少 used/worked 字段" in text
