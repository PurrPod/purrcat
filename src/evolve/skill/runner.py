"""Skill 串行测试流水线（SPEC-060）。

l0 静态校验 SKILL.md → l1 Trigger 激发测试 → l2 CLI 工具描述检查 → l3 skill-eval 图盲测。
严格串行，前一段失败立即终止；每个阶段在 iteration-N 下落一个结构化 JSON，
不再生成 HTML 报告。
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys

from src.harness.enums import TaskSource
from src.harness.process import Task
from src.harness.trace_snapshot import write_memory_trace
from src.utils.config import AGENT_VM_DIR
from src.utils.graph_api import graph_file

from src.evolve.common.parsing import extract_eval_json
from src.evolve.common.paths import latest_iteration_dir, next_iteration_dir
from src.evolve.common.report import now_iso as _now_iso, write_json as _write_json
from src.evolve.common.scoring import (
    calculate_stats as _calculate_stats,
    grade_eval_payload as _grade_eval_payload,
)
from src.evolve.skill.l0 import validate_skill_md
from src.evolve.skill.prompts import build_expected_output_prompt

STAGE_FILES = {"l0": "l0.json", "l1": "l1.json", "l2": "l2.json", "l3": "l3.json"}


def _skill_paths(workplace_id: str, skill_name: str) -> tuple:
    workplace_root = os.path.join(AGENT_VM_DIR, "skill_workplace", workplace_id)
    return workplace_root, os.path.join(workplace_root, skill_name)


def _iterations_root(skill_dir: str) -> str:
    return os.path.join(skill_dir, "evals", "iterations")


def allocate_iteration(skill_dir: str) -> tuple:
    """在技能目录 evals/iterations/ 下分配新的一代。"""
    iteration_dir, iteration_idx = next_iteration_dir(_iterations_root(skill_dir))
    os.makedirs(iteration_dir, exist_ok=True)
    return iteration_dir, iteration_idx


def _write_stage(iteration_dir: str, stage: str, data: dict) -> None:
    _write_json(os.path.join(iteration_dir, STAGE_FILES[stage]), data)


def _has_skill_eval_graph() -> bool:
    return os.path.exists(graph_file("skill_eval"))


def _docker_ready() -> tuple:
    """l3 前置检查：Docker CLI、daemon 与沙盒镜像是否可用。"""
    try:
        from src.utils.sandbox_setup import (
            SANDBOX_IMAGE_TAG,
            check_docker_running,
            check_image_exists,
            docker_cmd,
        )

        exe = docker_cmd()
        if not exe:
            return False, "未检测到 Docker CLI"
        if not check_docker_running(exe):
            return False, "Docker daemon 未启动"
        if not check_image_exists(exe, SANDBOX_IMAGE_TAG):
            return False, f"未找到沙盒镜像 {SANDBOX_IMAGE_TAG}"
        return True, ""
    except Exception as e:
        return False, f"Docker 检查失败: {e}"


def _read_json_file(path: str) -> dict:
    """读取结构化 JSON；缺失或损坏时返回空字典。"""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _load_evals(skill_dir: str) -> tuple:
    """返回 (evals_data, error)。"""
    path = os.path.join(skill_dir, "evals", "evals.json")
    if not os.path.exists(path):
        return None, f"未找到 {path}"
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), None
    except json.JSONDecodeError:
        return None, "evals.json 格式错误，无法解析为有效的 JSON。"


def run_l0(
    workplace_id: str, skill_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l0：校验 SKILL.md 的 frontmatter、字段格式与篇幅。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    started_at = _now_iso()
    try:
        result = validate_skill_md(skill_dir, skill_name)
    except Exception as e:
        result = {
            "passed": False,
            "checks": [],
            "metrics": {},
            "errors": [f"l0 校验崩溃: {e}"],
        }
    payload = {
        "stage": "l0",
        "skill_name": skill_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        **result,
    }
    _write_stage(iteration_dir, "l0", payload)
    return payload


def run_l1(
    workplace_id: str, skill_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l1：按 evals.json 的 triggers 逐条执行激发测试。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    started_at = _now_iso()
    evals_data, evals_error = _load_evals(skill_dir)

    if evals_error:
        payload = _l1_payload(
            skill_name,
            iteration_idx,
            started_at,
            passed=False,
            summary={"total": 0, "passed": 0, "failed": 0},
            cases=[],
            error=evals_error,
        )
        _write_stage(iteration_dir, "l1", payload)
        return payload

    triggers = evals_data.get("triggers", [])
    if not isinstance(triggers, list):
        triggers = []
    if not triggers:
        payload = _l1_payload(
            skill_name,
            iteration_idx,
            started_at,
            passed=False,
            summary={"total": 0, "passed": 0, "failed": 0},
            cases=[],
            error="evals.json 中没有任何 trigger 测试用例。",
        )
        _write_stage(iteration_dir, "l1", payload)
        return payload

    from pathlib import Path

    from src.utils.skill_helper import _parse_skill_md
    from src.tool.search.skill_search import SkillSearcher

    skill_md_path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.exists(skill_md_path):
        payload = _l1_payload(
            skill_name,
            iteration_idx,
            started_at,
            passed=False,
            summary={"total": len(triggers), "passed": 0, "failed": len(triggers)},
            cases=[],
            error="沙盒内未找到 SKILL.md。",
        )
        _write_stage(iteration_dir, "l1", payload)
        return payload

    try:
        parsed = _parse_skill_md(Path(skill_md_path))
    except Exception as e:
        payload = _l1_payload(
            skill_name,
            iteration_idx,
            started_at,
            passed=False,
            summary={"total": len(triggers), "passed": 0, "failed": len(triggers)},
            cases=[],
            error=f"SKILL.md 解析失败: {e}",
        )
        _write_stage(iteration_dir, "l1", payload)
        return payload
    metadata = parsed.get("metadata", {})
    sandbox_skill = {
        "name": str(metadata.get("name") or skill_name),
        "description": str(metadata.get("description") or metadata.get("desc") or ""),
        "content": parsed.get("content", ""),
        "dir_name": skill_name,
    }
    if not sandbox_skill["description"]:
        payload = _l1_payload(
            skill_name,
            iteration_idx,
            started_at,
            passed=False,
            summary={"total": len(triggers), "passed": 0, "failed": len(triggers)},
            cases=[],
            error="SKILL.md 的 frontmatter 缺少 description，无法参与激发检索。",
        )
        _write_stage(iteration_dir, "l1", payload)
        return payload

    searcher = SkillSearcher()
    trigger_cases = []
    passed_count = 0
    failed_count = 0
    warn_count = 0

    for idx, t_case in enumerate(triggers):
        if not isinstance(t_case, dict):
            trigger_cases.append(
                {
                    "index": idx + 1,
                    "query": "",
                    "should_trigger": True,
                    "hit": False,
                    "status": "fail",
                    "detail": "trigger 用例格式错误，缺少字段对象。",
                    "rank": None,
                    "score": None,
                    "competitors": [],
                }
            )
            failed_count += 1
            continue
        query = str(t_case.get("query", ""))
        should_trigger = t_case.get("should_trigger", True)
        item = {
            "index": idx + 1,
            "query": query,
            "should_trigger": bool(should_trigger),
        }

        try:
            res = searcher.simulate_trigger(query, sandbox_skill)
        except Exception as e:
            item.update(
                {
                    "hit": False,
                    "status": "fail",
                    "detail": f"框架崩溃: {e}",
                    "rank": None,
                    "score": None,
                    "competitors": [],
                }
            )
            trigger_cases.append(item)
            failed_count += 1
            continue

        hit = res["is_triggered"]
        item.update(
            {
                "hit": bool(hit),
                "rank": res.get("rank"),
                "score": res.get("score"),
                "competitors": res.get("competitors", []),
            }
        )
        if should_trigger and hit:
            item["status"] = "pass"
            item["detail"] = f"唤醒成功（排名第 {res['rank']}，得分 {res['score']}）"
            passed_count += 1
        elif should_trigger and not hit:
            item["status"] = "fail"
            item["detail"] = (
                f"激发失败（得分 {res['score']}，未进 Top 3 或低于唤醒阈值）"
            )
            failed_count += 1
        elif not should_trigger and not hit:
            item["status"] = "pass"
            item["detail"] = "反例拦截成功（技能保持静默）"
            passed_count += 1
        else:
            item["status"] = "warn"
            item["detail"] = (
                f"反例被唤醒（排名第 {res['rank']}，得分 {res['score']}），"
                "仅记为 warning，不阻断后续阶段"
            )
            warn_count += 1
        trigger_cases.append(item)

    summary = {
        "total": len(triggers),
        "passed": passed_count,
        "failed": failed_count,
        "warnings": warn_count,
    }
    payload = _l1_payload(
        skill_name,
        iteration_idx,
        started_at,
        passed=failed_count == 0,
        summary=summary,
        cases=trigger_cases,
        error="",
    )
    _write_stage(iteration_dir, "l1", payload)
    return payload


def _l1_payload(
    skill_name: str,
    iteration_idx: int,
    started_at: str,
    passed: bool,
    summary: dict,
    cases: list,
    error: str,
) -> dict:
    return {
        "stage": "l1",
        "skill_name": skill_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "passed": passed,
        "summary": summary,
        "cases": cases,
        "error": error,
    }


def _read_tools_registry(skill_dir: str) -> tuple:
    """读取 scripts/tools.json，返回 (path, entries, error)。"""
    path = os.path.join(skill_dir, "scripts", "tools.json")
    if not os.path.exists(path):
        return path, None, ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return path, None, f"scripts/tools.json 解析失败: {e}"
    if not isinstance(data, dict):
        return path, None, "scripts/tools.json 顶层必须是对象"
    tools = data.get("tools")
    if not isinstance(tools, list):
        return path, None, "scripts/tools.json 的 tools 必须是数组"
    entries = []
    for item in tools:
        if isinstance(item, str) and item.strip():
            entries.append(item.strip())
            continue
        script = item.get("script") if isinstance(item, dict) else None
        if isinstance(script, str) and script.strip():
            entries.append(script.strip())
            continue
        return (
            path,
            None,
            "scripts/tools.json 的 tools 条目必须是文件名或含 script 的对象",
        )
    return path, entries, ""


def _python_command() -> list | None:
    """返回可用的 Python 解释器前缀；打包后的后端不能复用 sys.executable。"""
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-B"]
    for candidate in ("python", "python3"):
        path = shutil.which(candidate)
        if path:
            return [path, "-B"]
    return None


def _tool_command(rel_path: str) -> list | None:
    """按扩展名选择解释器；只支持 .py / .sh。"""
    ext = os.path.splitext(rel_path)[1].lower()
    if ext == ".py":
        python = _python_command()
        return (python + [rel_path]) if python else None
    if ext == ".sh":
        return ["bash", rel_path]
    return None


def _tool_env() -> dict:
    """描述检查只需要最小环境，避免把宿主密钥暴露给技能脚本。"""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    for key in list(env):
        upper = key.upper()
        if any(
            marker in upper
            for marker in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        ):
            env.pop(key, None)
    return env


def _probe_tool(skill_dir: str, rel_path: str, flag: str) -> tuple:
    """在技能目录运行脚本的某个描述开关，返回 (stdout, error)。"""
    command = _tool_command(os.path.join("scripts", rel_path))
    if not command:
        return None, "不支持的脚本类型或缺少 Python 解释器（仅支持 .py / .sh）"
    env = _tool_env()
    try:
        proc = subprocess.run(
            command + [flag],
            cwd=skill_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return None, f"{flag} 执行超时（10s）"
    except OSError as e:
        return None, f"{flag} 执行失败: {e}"
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if proc.returncode != 0:
        detail = (stderr or stdout)[:300]
        return None, f"{flag} 退出码 {proc.returncode}: {detail}"
    if not stdout:
        return None, f"{flag} 没有输出"
    return stdout, ""


def _parse_help(text: str) -> dict:
    """从 --help 文本中提取 usage、参数说明和一句描述。"""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    usage_ok = any("usage" in line.lower() for line in lines)
    option_pattern = re.compile(r"^(-{1,2}[\w-]+|\[[^\]]+\]|<[^>]+>)")
    params = [line.strip() for line in lines if option_pattern.match(line.strip())][:50]
    description = ""
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("usage"):
            continue
        if option_pattern.match(stripped):
            continue
        description = stripped
        break
    return {"usage_ok": usage_ok, "params": params, "description": description}


def _check_tool(skill_dir: str, rel_path: str) -> dict:
    """l2 静态检查：只运行 --help，确认脚本能输出用法与参数说明。"""
    script_path = os.path.join(skill_dir, "scripts", rel_path)
    item = {
        "name": os.path.splitext(os.path.basename(rel_path))[0],
        "script": f"scripts/{rel_path}",
        "description": "",
        "help_text": "",
        "usage_ok": False,
        "params": [],
        "describe_mode": "help",
        "describe_ok": False,
        "schema_ok": False,
        "issues": [],
        "warnings": [],
    }
    if os.path.isabs(rel_path) or ".." in rel_path.replace("\\", "/").split("/"):
        item["issues"].append("脚本路径必须位于 scripts/ 下")
        return item
    if not os.path.isfile(script_path):
        item["issues"].append("脚本文件不存在")
        return item

    output, error = _probe_tool(skill_dir, rel_path, "--help")
    if output is None:
        item["issues"].append(error)
        return item

    parsed = _parse_help(output)
    item["help_text"] = output[:4000]
    item["description"] = parsed["description"] or output.splitlines()[0][:200]
    item["usage_ok"] = parsed["usage_ok"]
    item["params"] = parsed["params"]
    item["describe_ok"] = True
    item["schema_ok"] = parsed["usage_ok"] and bool(parsed["params"])
    if not parsed["usage_ok"]:
        item["warnings"].append("--help 未包含 usage 使用说明")
    if not parsed["params"]:
        item["warnings"].append("--help 未包含参数说明")
    return item


def run_l2(
    workplace_id: str, skill_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l2：运行注册脚本的 --help，检查用法与参数说明是否可见。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    started_at = _now_iso()
    scripts_dir = os.path.join(skill_dir, "scripts")
    registry_path, entries, registry_error = _read_tools_registry(skill_dir)
    provided = os.path.isdir(scripts_dir)

    registered = set(entries or [])
    unregistered = []
    if provided:
        for name in sorted(os.listdir(scripts_dir)):
            full_path = os.path.join(scripts_dir, name)
            if not os.path.isfile(full_path):
                continue
            if not name.lower().endswith((".py", ".sh")):
                continue
            if name == "__init__.py" or name in registered:
                continue
            unregistered.append(f"scripts/{name}")

    tools = []
    issues = []
    warnings = []
    skipped = False
    reason = ""
    if registry_error:
        issues.append(registry_error)
    elif entries is None:
        skipped = True
        reason = (
            "未提供 scripts/tools.json，脚本按内部辅助处理"
            if provided
            else "未提供 CLI 工具（可选）"
        )
    elif not entries:
        skipped = True
        reason = "scripts/tools.json 没有注册工具"
    else:
        for rel_path in entries:
            item = _check_tool(skill_dir, rel_path)
            tools.append(item)
            if not item["describe_ok"]:
                issues.append(f"{item['script']}: " + "；".join(item["issues"]))
            for warning in item["warnings"]:
                warnings.append(f"{item['script']}: {warning}")

    payload = {
        "stage": "l2",
        "skill_name": skill_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "passed": not issues,
        "skipped": skipped,
        "reason": reason,
        "provided": provided,
        "registry": "scripts/tools.json" if os.path.exists(registry_path) else "",
        "summary": {
            "total": len(tools),
            "passed": sum(1 for item in tools if item["describe_ok"]),
            "failed": sum(1 for item in tools if not item["describe_ok"]),
        },
        "tools": tools,
        "unregistered": unregistered,
        "issues": issues,
        "warnings": warnings,
    }
    _write_stage(iteration_dir, "l2", payload)
    return payload


async def _run_single_eval_case(
    case, skill_dir, iteration_dir, workplace_id, skill_name, iteration_idx
) -> dict:
    """在隔离目录里跑单个盲测用例，返回结构化结果。"""
    if not isinstance(case, dict):
        case = {}
    try:
        case_id = case.get("id", "unknown")
        eval_run_dir = os.path.join(iteration_dir, f"eval-{case_id}", "with_skill")
        sandbox_eval_dir = (
            f"/agent_vm/skill_workplace/{workplace_id}/{skill_name}"
            f"/evals/iterations/iteration-{iteration_idx}/eval-{case_id}/with_skill"
        )

        def ignore_eval_files(dir_path, contents):
            return ["evals", "README.md", ".git", ".gitignore", "__pycache__"]

        shutil.rmtree(eval_run_dir, ignore_errors=True)
        shutil.copytree(skill_dir, eval_run_dir, ignore=ignore_eval_files)
        outputs_dir = os.path.join(eval_run_dir, "outputs")
        os.makedirs(outputs_dir, exist_ok=True)

        assets_list = case.get("files", case.get("assets", []))
        for asset_path in assets_list:
            src_asset = os.path.join(skill_dir, asset_path)
            if os.path.exists(src_asset):
                dst_asset = os.path.join(eval_run_dir, os.path.basename(asset_path))
                if os.path.isdir(src_asset):
                    shutil.copytree(src_asset, dst_asset, dirs_exist_ok=True)
                else:
                    shutil.copy2(src_asset, dst_asset)

        prompt = str(case.get("prompt", ""))
        expected = str(case.get("expected_output", ""))
        assertions = case.get("assertions", [])
        if not isinstance(assertions, list):
            assertions = []
        remark = str(case.get("remark", ""))
        qa_expected = build_expected_output_prompt(expected, assertions)

        host_skill_md_path = os.path.abspath(os.path.join(eval_run_dir, "SKILL.md"))
        sandbox_skill_dir = f"/agent_vm/skill_workplace/{workplace_id}/{skill_name}"

        task_name = f"Eval_{skill_name}_{case_id}"
        task_id = f"eval_{workplace_id}_iter{iteration_idx}_{case_id}"

        task = Task(
            task_name=task_name,
            inputs={
                "host_skill_md_path": host_skill_md_path,
                "workplace_dir": sandbox_eval_dir,
                "prompt": prompt,
                "expected_output": qa_expected,
                "remark": remark,
                "iteration": iteration_idx,
                "skill_dir": sandbox_skill_dir,
            },
            executor="skill_eval",
            worker_kind="worker-team",
            task_id=task_id,
            source=TaskSource.EVOLVE,
        )

        res = await task.run()

        # 只统计执行工人（nd_agent_exec），不混入审查员与裁判的用量；
        # 旧任务没有节点账时回退到整任务总量。
        exec_stats = task.get_node_stats("nd_agent_exec")
        elapsed = exec_stats.get("execution_time", task.execution_time)
        tokens = exec_stats.get("tokens", task.total_tokens)

        agent_memory_path = os.path.join(
            task.checkpoint_dir, "nodes", "nd_agent_exec", "memory.jsonl"
        )
        iteration_trace = os.path.join(iteration_dir, "trace.md")
        write_memory_trace(agent_memory_path, iteration_trace)
        write_memory_trace(agent_memory_path, os.path.join(eval_run_dir, "trace.md"))
        if os.path.exists(agent_memory_path):
            for archive_dir in (iteration_dir, eval_run_dir):
                try:
                    shutil.copyfile(
                        agent_memory_path,
                        os.path.join(archive_dir, "executor_memory.jsonl"),
                    )
                except OSError:
                    pass

        outputs = res.get("outputs", {}) if isinstance(res.get("outputs"), dict) else {}
        judge_payload = _read_json_file(
            os.path.join(iteration_dir, "judge_result.json")
        )
        if not judge_payload:
            judge_payload, _ = extract_eval_json(outputs.get("eval_result"))
        judge_payload = judge_payload if isinstance(judge_payload, dict) else {}
        review_payload = _read_json_file(
            os.path.join(iteration_dir, "skill_review.json")
        )
        if not review_payload:
            review_payload, _ = extract_eval_json(outputs.get("skill_review"))
        review_payload = review_payload if isinstance(review_payload, dict) else {}

        if res.get("status") == "success":
            is_pass, reason, grading_data = _grade_eval_payload(outputs)
            judge_success = judge_payload.get("task_success")
            if isinstance(judge_success, bool) and not judge_success:
                is_pass = False
                judge_reason = str(judge_payload.get("success_reason") or "").strip()
                if judge_reason:
                    reason = f"{reason}\n裁判结论：{judge_reason}"
        else:
            is_pass = False
            reason = res.get("message", "执行异常中断")
            grading_data = {"summary": {"passed": False, "reason": reason}}

        try:
            from src.tool.bash import close_session

            await asyncio.to_thread(close_session, task.task_id)
        except Exception:
            pass

        return {
            "case_id": case_id,
            "prompt": prompt,
            "remark": remark,
            "expected_output": expected,
            "assertions": assertions,
            "pass": is_pass,
            "time_seconds": round(elapsed, 2),
            "tokens": tokens,
            "reason": reason,
            "grading": grading_data,
            "judge": judge_payload,
            "skill_review": review_payload,
            "trace": "trace.md",
        }

    except Exception as e:
        return {
            "case_id": case.get("id", "unknown"),
            "prompt": str(case.get("prompt", "")),
            "remark": str(case.get("remark", "")),
            "expected_output": str(case.get("expected_output", "")),
            "assertions": case.get("assertions", []),
            "pass": False,
            "time_seconds": 0,
            "tokens": 0,
            "reason": f"框架崩溃: {str(e)}",
            "grading": {},
            "judge": {},
            "skill_review": {},
            "trace": "",
        }


def _aggregate_results(results: list) -> tuple:
    """把单用例结果聚合为报告用例与 with_skill 统计摘要。"""
    benchmark_cases = [benchmark_item for benchmark_item, _, _ in results]

    pass_values = [1.0 if c["pass"] else 0.0 for c in benchmark_cases]
    time_values = [c["time_seconds"] for c in benchmark_cases]
    token_values = [c["tokens"] for c in benchmark_cases]

    run_summary = {
        "with_skill": {
            "pass_rate": _calculate_stats(pass_values),
            "time_seconds": _calculate_stats(time_values),
            "tokens": _calculate_stats(token_values),
        }
    }
    return benchmark_cases, run_summary


async def _run_l3(
    workplace_id: str, skill_name: str, iteration_dir: str, iteration_idx: int
) -> dict:
    """l3：串行运行 evals 中的盲测用例；不设通过/失败门禁。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    started_at = _now_iso()
    evals_data, evals_error = _load_evals(skill_dir)

    if evals_error:
        payload = _l3_payload(
            skill_name, iteration_idx, started_at, status="error", reason=evals_error
        )
        _write_stage(iteration_dir, "l3", payload)
        return payload

    cases = evals_data.get("evals", [])
    if not isinstance(cases, list):
        cases = []
    if not cases:
        payload = _l3_payload(
            skill_name,
            iteration_idx,
            started_at,
            status="skipped",
            reason="evals.json 中没有任何盲测用例。",
        )
        _write_stage(iteration_dir, "l3", payload)
        return payload

    if not _has_skill_eval_graph():
        payload = _l3_payload(
            skill_name,
            iteration_idx,
            started_at,
            status="skipped",
            reason="本地未安装 skill_eval 图，l3 已跳过。",
        )
        _write_stage(iteration_dir, "l3", payload)
        return payload

    docker_ok, docker_reason = _docker_ready()
    if not docker_ok:
        payload = _l3_payload(
            skill_name,
            iteration_idx,
            started_at,
            status="skipped",
            reason=f"Docker 不可用：{docker_reason}，l3 已跳过。",
        )
        _write_stage(iteration_dir, "l3", payload)
        return payload

    try:
        results = []
        for case in cases:
            results.append(
                await _run_single_eval_case(
                    case,
                    skill_dir,
                    iteration_dir,
                    workplace_id,
                    skill_name,
                    iteration_idx,
                )
            )

        _, run_summary = _aggregate_results(
            [(item, item["time_seconds"], item["tokens"]) for item in results]
        )
        payload = {
            "stage": "l3",
            "skill_name": skill_name,
            "iteration": iteration_idx,
            "started_at": started_at,
            "finished_at": _now_iso(),
            "status": "completed",
            "summary": run_summary,
            "cases_total": len(results),
            "cases_passed": sum(1 for item in results if item.get("pass")),
            "cases": results,
            "reason": "",
        }
    except Exception as e:
        payload = _l3_payload(
            skill_name,
            iteration_idx,
            started_at,
            status="error",
            reason=f"l3 框架崩溃: {e}",
        )
    _write_stage(iteration_dir, "l3", payload)
    return payload


def _l3_payload(
    skill_name: str, iteration_idx: int, started_at: str, status: str, reason: str
) -> dict:
    return {
        "stage": "l3",
        "skill_name": skill_name,
        "iteration": iteration_idx,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "status": status,
        "summary": {},
        "cases_total": 0,
        "cases_passed": 0,
        "cases": [],
        "reason": reason,
    }


async def run_skill_pipeline_async(
    workplace_id: str, skill_name: str, run_l3_stage: bool = True
) -> dict:
    """串行执行 l0 → l1 → l2 → l3；任一前序阶段失败立即返回。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    if not os.path.isdir(skill_dir):
        return {
            "ok": False,
            "stopped_at": "l0",
            "iteration": 0,
            "iteration_dir": "",
            "error": f"未找到技能沙盒目录 {skill_dir}",
        }

    iteration_dir, iteration_idx = allocate_iteration(skill_dir)
    result = {
        "ok": True,
        "stopped_at": None,
        "iteration": iteration_idx,
        "iteration_dir": iteration_dir,
        "error": "",
        "l0": None,
        "l1": None,
        "l2": None,
        "l3": None,
    }

    l0_result = run_l0(workplace_id, skill_name, iteration_dir, iteration_idx)
    result["l0"] = l0_result
    if not l0_result["passed"]:
        result.update({"ok": False, "stopped_at": "l0"})
        return result

    l1_result = run_l1(workplace_id, skill_name, iteration_dir, iteration_idx)
    result["l1"] = l1_result
    if not l1_result["passed"]:
        result.update({"ok": False, "stopped_at": "l1"})
        return result

    l2_result = run_l2(workplace_id, skill_name, iteration_dir, iteration_idx)
    result["l2"] = l2_result
    if not l2_result["passed"]:
        result.update({"ok": False, "stopped_at": "l2"})
        return result

    if run_l3_stage:
        result["l3"] = await _run_l3(
            workplace_id, skill_name, iteration_dir, iteration_idx
        )
    return result


def run_skill_pipeline(
    workplace_id: str, skill_name: str, run_l3_stage: bool = True
) -> dict:
    """同步入口：后台线程与测试直接调用。"""
    return asyncio.run(run_skill_pipeline_async(workplace_id, skill_name, run_l3_stage))


async def run_l3_only_async(workplace_id: str, skill_name: str) -> dict:
    """审批通过后只在最新一代里运行 l3。"""
    _, skill_dir = _skill_paths(workplace_id, skill_name)
    iteration_dir, iteration_idx = latest_iteration_dir(_iterations_root(skill_dir))
    if not iteration_dir:
        return {
            "ok": False,
            "stopped_at": "l3",
            "iteration": 0,
            "iteration_dir": "",
            "error": "未找到可复用的 iteration 目录，请重新提交测试。",
            "l3": None,
        }
    l3_result = await _run_l3(workplace_id, skill_name, iteration_dir, iteration_idx)
    return {
        "ok": l3_result["status"] != "error",
        "stopped_at": None,
        "iteration": iteration_idx,
        "iteration_dir": iteration_dir,
        "error": l3_result.get("reason", ""),
        "l3": l3_result,
    }


def run_l3_only(workplace_id: str, skill_name: str) -> dict:
    return asyncio.run(run_l3_only_async(workplace_id, skill_name))
