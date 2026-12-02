"""MCP 串行测试流水线（SPEC-064）。

l0 配置与源码结构 → l1 工具注册与用例执行 → l2 意图检索，严格串行，
前序失败立即终止；每个阶段在 iteration-N 下落一个结构化 JSON。
"""

import json
import os

from src.utils.config import AGENT_VM_DIR

from src.evolve.common.paths import next_iteration_dir as _next_iteration_dir
from src.evolve.common.report import now_iso as _now_iso, write_json as _write_json

STAGE_FILES = {"l0": "l0.json", "l1": "l1.json", "l2": "l2.json"}
_MCP_CONFIG_FILES = ("mcp_config.json", "mcp_server_config.json")


def _mcp_config_path(mcp_dir: str) -> tuple:
    """返回 (配置路径, 文件名)：兼容旧沙盒的 mcp_server_config.json。"""
    for fname in _MCP_CONFIG_FILES:
        path = os.path.join(mcp_dir, fname)
        if os.path.isfile(path):
            return path, fname
    return "", ""


def _mcp_server_conf(config, name: str) -> dict:
    """兼容新版 mcpServers.<name> 与旧版根级 command/args 两种结构。"""
    if not isinstance(config, dict):
        return {}
    servers = config.get("mcpServers")
    if isinstance(servers, dict):
        conf = servers.get(name)
        if isinstance(conf, dict):
            return conf
        for value in servers.values():
            if isinstance(value, dict):
                return value
        return {}
    return config


def _paths(workplace_id: str, mcp_name: str) -> tuple:
    workplace_root = os.path.join(AGENT_VM_DIR, "mcp_workplace", workplace_id)
    return workplace_root, os.path.join(workplace_root, mcp_name)


def _read_json(path: str) -> tuple:
    """返回 (data, error)。"""
    if not os.path.exists(path):
        return None, "文件不存在"
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), None
    except json.JSONDecodeError as e:
        return None, f"JSON 解析失败：{e}"
    except OSError as e:
        return None, f"读取失败：{e}"


def _check(check_id: str, ok: bool, detail: str) -> dict:
    return {"id": check_id, "ok": bool(ok), "detail": detail}


def _execution_passed(result: dict) -> bool:
    """兼容旧产物：无 verdict 时回退为“成功返回即通过”。"""
    verdict = result.get("verdict")
    if verdict is None:
        return result.get("status") == "success"
    return verdict == "pass"


def _tool_modules(mcp_dir: str) -> list:
    tools_dir = os.path.join(mcp_dir, "tools")
    if not os.path.isdir(tools_dir):
        return []
    return sorted(
        name
        for name in os.listdir(tools_dir)
        if name.endswith(".py") and name != "__init__.py"
    )


def _read_source(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def run_l0(
    workplace_id: str, mcp_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l0：MCP 配置（兼容旧版 `mcp_server_config.json`）与 app/server/tools 源码结构校验。"""
    _, mcp_dir = _paths(workplace_id, mcp_name)
    started_at = _now_iso()
    checks = []
    errors = []

    config_path, config_name = _mcp_config_path(mcp_dir)
    checks.append(
        _check(
            "config_exists",
            bool(config_path),
            f"{config_name} 存在"
            if config_path
            else "缺少 mcp_config.json / mcp_server_config.json",
        )
    )
    config, config_error = (
        _read_json(config_path) if config_path else (None, "文件不存在")
    )
    checks.append(
        _check(
            "config_json",
            config is not None,
            "JSON 解析通过" if config is not None else str(config_error),
        )
    )
    servers = config.get("mcpServers") if isinstance(config, dict) else None
    has_servers = isinstance(servers, dict)
    legacy_conf = isinstance(config, dict) and not has_servers
    checks.append(
        _check(
            "config_servers",
            has_servers or legacy_conf,
            "mcpServers 为对象"
            if has_servers
            else (
                f"旧版根级配置（{config_name}）"
                if legacy_conf
                else "缺少 mcpServers 对象或根级 command"
            ),
        )
    )
    server_conf = (
        _mcp_server_conf(config, mcp_name) if isinstance(config, dict) else None
    )
    checks.append(
        _check(
            "config_server",
            isinstance(server_conf, dict),
            f"存在 mcpServers.{mcp_name}"
            if has_servers and isinstance(server_conf, dict)
            else (
                "旧版根级 command/args 可直接使用"
                if legacy_conf
                else f"缺少 mcpServers.{mcp_name} 配置对象"
            ),
        )
    )
    server_conf = server_conf if isinstance(server_conf, dict) else {}
    command = server_conf.get("command")
    checks.append(
        _check(
            "config_command",
            isinstance(command, str) and bool(command.strip()),
            "command 为启动命令" if command else "command 缺失或不是字符串",
        )
    )
    args = server_conf.get("args")
    args_ok = isinstance(args, list) and all(isinstance(a, str) for a in args)
    checks.append(
        _check(
            "config_args",
            args_ok and bool(args),
            "args 为字符串数组"
            if args_ok and args
            else "args 缺失、为空或含非字符串项",
        )
    )
    env = server_conf.get("env", {})
    env_ok = isinstance(env, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    )
    checks.append(
        _check(
            "config_env",
            env_ok,
            "env 为字符串键值对" if env_ok else "env 必须为字符串键值对",
        )
    )

    app_path = os.path.join(mcp_dir, "app.py")
    app_src = _read_source(app_path)
    checks.append(
        _check(
            "app_exists",
            os.path.isfile(app_path),
            "app.py 存在" if app_src else "缺少 app.py",
        )
    )
    checks.append(
        _check(
            "app_mcpserver",
            "MCPServer(" in app_src,
            "app.py 使用 MCPServer"
            if "MCPServer(" in app_src
            else "app.py 未找到 MCPServer(...)",
        )
    )
    server_path = os.path.join(mcp_dir, "server.py")
    server_src = _read_source(server_path)
    checks.append(
        _check(
            "server_exists",
            os.path.isfile(server_path),
            "server.py 存在" if server_src else "缺少 server.py",
        )
    )
    checks.append(
        _check(
            "server_run",
            "mcp.run(" in server_src,
            "server.py 调用 mcp.run(...)"
            if "mcp.run(" in server_src
            else "server.py 未找到 mcp.run(...) 入口",
        )
    )

    modules = _tool_modules(mcp_dir)
    checks.append(
        _check(
            "tools_dir",
            os.path.isdir(os.path.join(mcp_dir, "tools")),
            "tools/ 目录存在"
            if os.path.isdir(os.path.join(mcp_dir, "tools"))
            else "缺少 tools/ 目录",
        )
    )
    checks.append(
        _check(
            "tools_modules",
            bool(modules),
            f"发现 {len(modules)} 个工具模块" if modules else "tools/ 下没有工具模块",
        )
    )
    imported = any(
        line.strip().startswith(("import tools", "from tools"))
        for line in server_src.splitlines()
    )
    checks.append(
        _check(
            "tools_imported",
            imported,
            "server.py 已导入 tools 模块"
            if imported
            else "server.py 未导入 tools 模块，工具不会注册",
        )
    )

    evals_path = os.path.join(mcp_dir, "evals", "evals.json")
    evals_data, evals_error = _read_json(evals_path)
    checks.append(
        _check(
            "evals_json",
            evals_data is not None,
            "evals.json 解析通过" if evals_data is not None else str(evals_error),
        )
    )
    executions = evals_data.get("executions") if isinstance(evals_data, dict) else None
    checks.append(
        _check(
            "evals_executions",
            isinstance(executions, list) and bool(executions),
            f"executions 共 {len(executions)} 条"
            if executions
            else "evals.json 缺少 executions 用例",
        )
    )

    for item in checks:
        if not item["ok"]:
            errors.append(f"{item['id']}: {item['detail']}")
    payload = {
        "stage": "l0",
        "mcp_name": mcp_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "passed": not errors,
        "checks": checks,
        "metrics": {"tools": len(modules)},
        "errors": errors,
    }
    _write_json(os.path.join(iteration_dir, STAGE_FILES["l0"]), payload)
    return payload


def run_l1(
    workplace_id: str, mcp_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l1：读取沙盒自测快照，校验工具注册与执行用例通过情况。"""
    _, mcp_dir = _paths(workplace_id, mcp_name)
    started_at = _now_iso()
    outputs_dir = os.path.join(mcp_dir, "evals", "outputs")

    evals_data, evals_error = _read_json(os.path.join(mcp_dir, "evals", "evals.json"))
    executions = evals_data.get("executions") if isinstance(evals_data, dict) else []
    executions = executions if isinstance(executions, list) else []

    schema_dump, schema_error = _read_json(
        os.path.join(outputs_dir, "schema_dump.json")
    )
    if not isinstance(schema_dump, list):
        schema_dump = []
    results, results_error = _read_json(
        os.path.join(outputs_dir, "execution_results.json")
    )
    if not isinstance(results, list):
        results = []

    tools = []
    for tool in schema_dump:
        if not isinstance(tool, dict):
            continue
        properties = (
            tool.get("inputSchema", {}).get("properties", {})
            if isinstance(tool.get("inputSchema"), dict)
            else {}
        )
        tools.append(
            {
                "name": str(tool.get("name") or ""),
                "description": str(tool.get("description") or ""),
                "params": len(properties),
                "has_output_schema": bool(tool.get("outputSchema")),
            }
        )

    case_items = []
    passed_count = 0
    for idx, res in enumerate(results):
        res = res if isinstance(res, dict) else {}
        case = (
            executions[idx]
            if idx < len(executions) and isinstance(executions[idx], dict)
            else {}
        )
        passed = _execution_passed(res)
        if passed:
            passed_count += 1
        state = res.get("status", "exception")
        case_items.append(
            {
                "index": idx + 1,
                "tool": str(res.get("tool") or case.get("tool") or ""),
                "description": str(case.get("description") or ""),
                "arguments": case.get("arguments", {}),
                "status": state,
                "passed": passed,
                "result": str(res.get("result") or ""),
                "error": str(res.get("error") or ""),
                "reason": str(res.get("reason") or ""),
            }
        )

    errors = []
    if evals_error:
        errors.append(f"evals.json: {evals_error}")
    if not schema_dump:
        errors.append(f"工具注册失败：{schema_error or 'schema_dump.json 为空'}")
    if results_error:
        errors.append(f"执行结果缺失：{results_error}")
    if results and len(results) != len(executions):
        errors.append(
            f"用例数量不一致：evals.json 有 {len(executions)} 条，实际结果 {len(results)} 条"
        )
    failed_count = len(results) - passed_count
    if failed_count:
        errors.append(f"{failed_count} 条执行用例未通过")

    payload = {
        "stage": "l1",
        "mcp_name": mcp_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "passed": not errors,
        "summary": {
            "tools": len(schema_dump),
            "total": len(results),
            "passed": passed_count,
            "failed": failed_count,
        },
        "tools": tools,
        "cases": case_items,
        "errors": errors,
    }
    _write_json(os.path.join(iteration_dir, STAGE_FILES["l1"]), payload)
    return payload


def run_l2(
    workplace_id: str, mcp_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l2：按 evals.json 的 triggers 逐条执行意图检索测试。"""
    _, mcp_dir = _paths(workplace_id, mcp_name)
    started_at = _now_iso()
    evals_data, evals_error = _read_json(os.path.join(mcp_dir, "evals", "evals.json"))
    triggers = evals_data.get("triggers") if isinstance(evals_data, dict) else []
    triggers = triggers if isinstance(triggers, list) else []

    schema_dump, schema_error = _read_json(
        os.path.join(mcp_dir, "evals", "outputs", "schema_dump.json")
    )
    if not isinstance(schema_dump, list):
        schema_dump = []

    cases = []
    passed_count = 0
    failed_count = 0
    warn_count = 0
    errors = []
    if evals_error:
        errors.append(f"evals.json: {evals_error}")
    elif not triggers:
        errors.append("evals.json 中没有任何 trigger 测试用例")
    elif not schema_dump:
        errors.append(f"无法分析意图检索：{schema_error or '工具注册为空'}")

    if triggers and schema_dump:
        from src.tool.search.mcp_search import MCPSearcher

        searcher = MCPSearcher()
        for idx, t_case in enumerate(triggers):
            t_case = t_case if isinstance(t_case, dict) else {}
            query = str(t_case.get("query") or "")
            expected_tool = t_case.get("expected_tool")
            res = searcher.simulate_trigger(query, mcp_name, schema_dump, expected_tool)
            hit = bool(res.get("is_triggered"))
            item = {
                "index": idx + 1,
                "query": query,
                "expected_tool": expected_tool,
                "hit": hit,
                "rank": res.get("rank"),
                "score": res.get("score"),
                "competitors": res.get("competitors") or [],
            }
            if expected_tool:
                if hit:
                    item["status"] = "pass"
                    item["detail"] = (
                        f"唤醒成功（抢占第 {res.get('rank')} 名，得分 {res.get('score')}）"
                    )
                    passed_count += 1
                else:
                    item["status"] = "fail"
                    item["detail"] = (
                        f"激发失败（得分 {res.get('score')}，未进 Top 5 或低于唤醒阈值）"
                    )
                    failed_count += 1
            elif not hit:
                item["status"] = "pass"
                item["detail"] = "反例拦截成功（工具保持静默）"
                passed_count += 1
            else:
                item["status"] = "warn"
                item["detail"] = (
                    f"反例被激活（抢占第 {res.get('rank')} 名，仅告警，不阻断）"
                )
                warn_count += 1
            cases.append(item)
        if failed_count:
            errors.append(f"{failed_count} 条 trigger 用例未唤醒")

    payload = {
        "stage": "l2",
        "mcp_name": mcp_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "passed": not errors,
        "summary": {
            "total": len(triggers),
            "passed": passed_count,
            "failed": failed_count,
            "warnings": warn_count,
        },
        "cases": cases,
        "errors": errors,
    }
    _write_json(os.path.join(iteration_dir, STAGE_FILES["l2"]), payload)
    return payload


def run_mcp_pipeline(workplace_id: str, mcp_name: str) -> dict:
    """串行执行 l0 → l1 → l2；任一前序阶段失败立即返回。"""
    workplace_root, mcp_dir = _paths(workplace_id, mcp_name)
    if not os.path.isdir(mcp_dir):
        return {
            "ok": False,
            "stopped_at": "l0",
            "iteration": 0,
            "iteration_dir": "",
            "error": f"未找到 MCP 沙盒目录 {mcp_dir}",
            "l0": None,
            "l1": None,
            "l2": None,
        }

    iteration_dir, iteration_idx = _next_iteration_dir(workplace_root)
    os.makedirs(iteration_dir, exist_ok=True)
    result = {
        "ok": True,
        "stopped_at": None,
        "iteration": iteration_idx,
        "iteration_dir": iteration_dir,
        "error": "",
        "l0": None,
        "l1": None,
        "l2": None,
    }

    l0 = run_l0(workplace_id, mcp_name, iteration_dir, iteration_idx)
    result["l0"] = l0
    if not l0["passed"]:
        result.update(
            {"ok": False, "stopped_at": "l0", "error": "；".join(l0["errors"])}
        )
        return result

    l1 = run_l1(workplace_id, mcp_name, iteration_dir, iteration_idx)
    result["l1"] = l1
    if not l1["passed"]:
        result.update(
            {"ok": False, "stopped_at": "l1", "error": "；".join(l1["errors"])}
        )
        return result

    l2 = run_l2(workplace_id, mcp_name, iteration_dir, iteration_idx)
    result["l2"] = l2
    if not l2["passed"]:
        result.update(
            {"ok": False, "stopped_at": "l2", "error": "；".join(l2["errors"])}
        )
    return result


def summarize_result(result: dict) -> str:
    """把流水线结果压成一条系统通知文本。"""
    if result.get("iteration") == 0:
        return f"❌ {result.get('error') or '流水线未启动'}"
    lines = []
    if result.get("ok"):
        lines.append("l0 / l1 / l2 全部通过。")
    else:
        lines.append(f"流水线在 {result.get('stopped_at')} 阶段终止。")
        if result.get("error"):
            lines.append(f"原因：{result['error']}")
    l0 = result.get("l0") or {}
    if l0:
        passed = len([c for c in l0.get("checks", []) if c.get("ok")])
        lines.append(f"l0 配置与结构：{passed}/{len(l0.get('checks', []))}")
    l1 = result.get("l1") or {}
    if l1:
        s = l1.get("summary") or {}
        lines.append(
            f"l1 注册与执行：{s.get('tools', 0)} 个工具，"
            f"{s.get('passed', 0)}/{s.get('total', 0)} 用例通过"
        )
    l2 = result.get("l2") or {}
    if l2:
        s = l2.get("summary") or {}
        lines.append(
            f"l2 意图检索：{s.get('passed', 0)}/{s.get('total', 0)} 通过"
            + (f"，{s.get('warnings')} 条告警" if s.get("warnings") else "")
        )
    lines.append(f"报告：iteration-{result.get('iteration')}")
    return "\n".join(lines)
