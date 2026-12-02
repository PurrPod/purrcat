"""Evolve 评估流水线的纯逻辑阶段（SPEC-013）。"""

from __future__ import annotations

import json

from src.evolve.mcp.pipeline import _execution_passed
from src.evolve.sensor.evaluator import _static_checks, _summarize_cases
from src.evolve.skill.evaluator import _aggregate_results


def _sensor_script(with_issues: bool = False) -> str:
    if with_issues:
        return (
            "import os\n"
            "import sys\n"
            "TOKEN = os.environ.get('MY_TOKEN')\n"
            "API_KEY = '0123456789abcdef0123'\n"
            "sys.exit(1)\n"
        )
    return (
        "# /// script\n"
        "# ///\n"
        "import os\n"
        "import sys\n"
        "sys.stdout = sys.stderr\n"
        "TOKEN = os.environ.get('MY_TOKEN')\n"
    )


def test_sensor_static_checks_all_green():
    cases = _static_checks(
        _sensor_script(), {"name": "demo", "env": {"MY_TOKEN": ""}}, "", "demo"
    )
    by_id = {case["id"]: case for case in cases}
    assert by_id["pep723"]["pass"] is True
    assert by_id["stdout_redirect"]["pass"] is True
    assert by_id["no_force_exit"]["pass"] is True
    assert by_id["no_hardcoded_secret"]["pass"] is True
    assert by_id["config_valid"]["pass"] is True
    assert by_id["env_declared"]["pass"] is True
    assert "env_unused" not in by_id
    assert all(case["layer"] == "L0" for case in cases)


def test_sensor_static_checks_surface_every_violation():
    config = {"name": "other", "env": {"MY_TOKEN": "", "UNUSED": ""}}
    cases = _static_checks(_sensor_script(True), config, "", "demo")
    by_id = {case["id"]: case for case in cases}
    assert by_id["pep723"]["pass"] is False
    assert by_id["stdout_redirect"]["pass"] is False
    assert by_id["no_force_exit"]["pass"] is False
    assert by_id["no_hardcoded_secret"]["pass"] is False
    assert by_id["config_valid"]["pass"] is False
    # MY_TOKEN 在代码里读取但配置的 name 不符，声明集合仍来自 env 键。
    assert by_id["env_unused"]["pass"] is False
    assert by_id["env_unused"]["level"] == "warn"


def test_sensor_static_checks_report_config_parse_error():
    cases = _static_checks(_sensor_script(), {}, "JSON 解析失败", "demo")
    by_id = {case["id"]: case for case in cases}
    assert by_id["config_valid"]["pass"] is False
    assert by_id["config_valid"]["detail"] == "JSON 解析失败"
    # 配置读不出来时 declared 为空，代码读取的 env 键必然被判为未声明。
    assert by_id["env_declared"]["pass"] is False


def test_sensor_summary_counts_errors_and_warnings():
    cases = [
        {"pass": True, "level": "error"},
        {"pass": False, "level": "error"},
        {"pass": False, "level": "warn"},
    ]
    assert _summarize_cases(cases) == {
        "passed": 1,
        "total": 3,
        "errors": 1,
        "warnings": 1,
    }


def test_read_eval_report_includes_trace_meta(tmp_path, monkeypatch):
    """SPEC-060：报告接口带回 trace_to_skill 的 token 基准，供节省对比使用。"""
    from src.server.api import evolve_service

    skill_dir = tmp_path / "demo-skill"
    iter_dir = skill_dir / "evals" / "iterations" / "iteration-1"
    iter_dir.mkdir(parents=True)
    (skill_dir / "evals" / "trace_to_skill.json").write_text(
        json.dumps({"consumed_total": 128000}), encoding="utf-8"
    )
    (iter_dir / "l3.json").write_text(json.dumps({"stage": "l3"}), encoding="utf-8")
    monkeypatch.setattr(
        evolve_service,
        "_iterations_base",
        lambda *_: str(skill_dir / "evals" / "iterations"),
    )

    data = evolve_service.read_eval_report("skill", "wp", 1)

    assert data["stages"]["l3"] == {"stage": "l3"}
    assert data["trace"]["consumed_total"] == 128000


def test_mcp_execution_verdict_prefers_explicit_verdict():
    assert _execution_passed({"verdict": "pass", "status": "exception"}) is True
    assert _execution_passed({"verdict": "fail", "status": "success"}) is False
    # 旧产物没有 verdict 时回退到 status。
    assert _execution_passed({"status": "success"}) is True
    assert _execution_passed({"status": "exception"}) is False
    # verdict 显式为 null 也按旧产物处理。
    assert _execution_passed({"verdict": None, "status": "success"}) is True


def test_mcp_stage_trigger_negative_firing_is_warning_only(tmp_path, monkeypatch):
    """SPEC-063 / SPEC-064：正例未激活 = fail，反例被激活 = warn（不阻断）。"""
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    mcp_dir = tmp_path / "mcp_workplace" / "wp" / "demo"
    (mcp_dir / "evals" / "outputs").mkdir(parents=True)
    (mcp_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "triggers": [
                    {"query": "正例", "expected_tool": "demo"},
                    {"query": "反例", "expected_tool": None},
                ]
            }
        ),
        encoding="utf-8",
    )
    (mcp_dir / "evals" / "outputs" / "schema_dump.json").write_text(
        json.dumps([{"name": "demo", "description": "", "inputSchema": {}}]),
        encoding="utf-8",
    )

    class FakeSearcher:
        def simulate_trigger(self, query, mcp_name, schema_dump, expected_tool):
            return {
                "is_triggered": expected_tool is None,
                "rank": 2,
                "score": 0.91,
                "competitors": [],
            }

    monkeypatch.setattr(
        "src.tool.search.mcp_search.MCPSearcher", lambda: FakeSearcher()
    )
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir(parents=True)

    payload = pipeline.run_l2("wp", "demo", str(iteration_dir), 1)

    assert payload["passed"] is False
    assert [c["status"] for c in payload["cases"]] == ["fail", "warn"]
    assert payload["summary"]["warnings"] == 1
    assert (iteration_dir / "l2.json").exists()


def _mcp_sandbox(root, name: str = "demo"):
    mcp_dir = root / "mcp_workplace" / "wp" / name
    (mcp_dir / "tools").mkdir(parents=True)
    (mcp_dir / "evals" / "outputs").mkdir(parents=True)
    (mcp_dir / "mcp_config.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    name: {"command": "uv", "args": ["run", "server.py"], "env": {}}
                }
            }
        ),
        encoding="utf-8",
    )
    (mcp_dir / "app.py").write_text(
        'from mcp.server import MCPServer\nmcp = MCPServer("demo")\n',
        encoding="utf-8",
    )
    (mcp_dir / "server.py").write_text(
        "from app import mcp\nimport tools.demo\n\n"
        "def main():\n    mcp.run(transport='stdio')\n",
        encoding="utf-8",
    )
    (mcp_dir / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (mcp_dir / "tools" / "demo.py").write_text(
        "from app import mcp\n", encoding="utf-8"
    )
    (mcp_dir / "evals" / "evals.json").write_text(
        json.dumps({"executions": [{"tool": "demo", "arguments": {}}], "triggers": []}),
        encoding="utf-8",
    )
    return mcp_dir


def test_mcp_l0_accepts_valid_config_and_structure(tmp_path, monkeypatch):
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    _mcp_sandbox(tmp_path)
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir()

    payload = pipeline.run_l0("wp", "demo", str(iteration_dir), 1)

    assert payload["passed"] is True
    assert payload["metrics"]["tools"] == 1
    assert all(c["ok"] for c in payload["checks"])
    assert (iteration_dir / "l0.json").exists()


def test_mcp_l0_accepts_legacy_config_and_structure(tmp_path, monkeypatch):
    """旧沙盒使用根级 mcp_server_config.json，l0 也要能通过。"""
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    mcp_dir = _mcp_sandbox(tmp_path)
    (mcp_dir / "mcp_config.json").unlink()
    (mcp_dir / "mcp_server_config.json").write_text(
        json.dumps({"command": "uv", "args": ["run", "server.py"], "env": {}}),
        encoding="utf-8",
    )
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir()

    payload = pipeline.run_l0("wp", "demo", str(iteration_dir), 1)

    assert payload["passed"] is True
    assert all(c["ok"] for c in payload["checks"])


def test_mcp_l0_rejects_broken_config_and_missing_structure(tmp_path, monkeypatch):
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    mcp_dir = _mcp_sandbox(tmp_path)
    (mcp_dir / "mcp_config.json").write_text("{broken", encoding="utf-8")
    (mcp_dir / "server.py").unlink()
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir()

    payload = pipeline.run_l0("wp", "demo", str(iteration_dir), 1)

    by_id = {c["id"]: c for c in payload["checks"]}
    assert payload["passed"] is False
    assert by_id["config_json"]["ok"] is False
    assert by_id["server_exists"]["ok"] is False
    assert payload["errors"]


def test_mcp_l1_reads_registration_and_execution_snapshots(tmp_path, monkeypatch):
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    mcp_dir = _mcp_sandbox(tmp_path)
    outputs = mcp_dir / "evals" / "outputs"
    (outputs / "schema_dump.json").write_text(
        json.dumps(
            [
                {
                    "name": "demo",
                    "description": "示例工具",
                    "inputSchema": {"properties": {"x": {}}},
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (outputs / "execution_results.json").write_text(
        json.dumps(
            [
                {
                    "tool": "demo",
                    "verdict": "pass",
                    "status": "success",
                    "result": "ok",
                }
            ]
        ),
        encoding="utf-8",
    )
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir()

    payload = pipeline.run_l1("wp", "demo", str(iteration_dir), 1)

    assert payload["passed"] is True
    assert payload["summary"] == {"tools": 1, "total": 1, "passed": 1, "failed": 0}
    assert payload["tools"][0]["params"] == 1
    assert (iteration_dir / "l1.json").exists()


def test_mcp_l1_fails_when_execution_case_fails(tmp_path, monkeypatch):
    from src.evolve.mcp import pipeline

    monkeypatch.setattr(pipeline, "AGENT_VM_DIR", str(tmp_path))
    mcp_dir = _mcp_sandbox(tmp_path)
    outputs = mcp_dir / "evals" / "outputs"
    (outputs / "schema_dump.json").write_text(
        json.dumps([{"name": "demo", "description": "", "inputSchema": {}}]),
        encoding="utf-8",
    )
    (outputs / "execution_results.json").write_text(
        json.dumps([{"tool": "demo", "verdict": "fail", "status": "success"}]),
        encoding="utf-8",
    )
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir()

    payload = pipeline.run_l1("wp", "demo", str(iteration_dir), 1)

    assert payload["passed"] is False
    assert payload["summary"]["failed"] == 1
    assert payload["errors"]


def test_read_eval_report_returns_mcp_stages(tmp_path, monkeypatch):
    from src.server.api import evolve_service

    monkeypatch.setattr(evolve_service, "AGENT_VM_DIR", str(tmp_path))
    iteration_dir = tmp_path / "mcp_workplace" / "wp" / "iteration-1"
    iteration_dir.mkdir(parents=True)
    (iteration_dir / "l0.json").write_text(
        json.dumps({"stage": "l0", "passed": True}), encoding="utf-8"
    )

    data = evolve_service.read_eval_report("mcp", "wp", 1)

    assert data["stages"]["l0"] == {"stage": "l0", "passed": True}
    assert data["stages"]["l1"] is None
    assert data["stages"]["l2"] is None
    assert data["trace"] == {}


def test_skill_aggregate_results_builds_run_summary():
    cases, summary = _aggregate_results(
        [
            (
                {
                    "case_id": "a",
                    "pass": True,
                    "time_seconds": 1.5,
                    "tokens": 10,
                    "reason": "",
                },
                1.5,
                10,
            ),
            (
                {
                    "case_id": "b",
                    "pass": False,
                    "time_seconds": 2.5,
                    "tokens": 20,
                    "reason": "bad",
                },
                2.5,
                20,
            ),
        ]
    )
    assert [case["case_id"] for case in cases] == ["a", "b"]
    assert summary == {
        "with_skill": {
            "pass_rate": {"mean": 0.5, "stddev": 0.5},
            "time_seconds": {"mean": 2.0, "stddev": 0.5},
            "tokens": {"mean": 15.0, "stddev": 5.0},
        }
    }
