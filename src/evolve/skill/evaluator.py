"""Skill 测试后台入口（SPEC-060）。

提交测试时先跑 l0 + l1 + l2（免审）；通过后等待用户批准 l3；极简 UI 手动运行则
在新一代里串行跑完 l0 → l1 → l2 → l3。所有阶段结果由 runner 落盘为结构化 JSON。
"""

import os
import threading

from src.utils.config import AGENT_VM_DIR

from src.evolve.common.report import now_iso as _now_iso
from src.evolve.skill import runner
from src.evolve.skill.eval_state import eval_thread_name, precheck_thread_name
from src.evolve.skill.trace import find_skill_dir, merge_trace


def _push(message: str) -> None:
    from src.agent.manager import manager

    manager.agent_force_push(message, type="system")


def _update_request(request_id: str, status: str, feedback: str = "") -> None:
    """把沙盒测试请求从 pending 推进到失败 / 待审批 / 仅 l1 状态。"""
    if not request_id:
        return
    from src.tool.request.request_operations import (
        REQUEST_LOCK,
        REQUESTS_FILE,
        read_requests,
        write_requests,
    )

    if not os.path.exists(REQUESTS_FILE):
        return
    with REQUEST_LOCK:
        try:
            data = read_requests()
        except Exception:
            return
        req = data.get(request_id)
        if not req:
            return
        req["status"] = status
        if feedback:
            req["feedback"] = feedback
        write_requests(data)


def _stage_failure_text(skill_name: str, result: dict) -> str:
    stage = result.get("stopped_at")
    if stage == "l0":
        l0 = result.get("l0") or {}
        errors = "；".join((l0.get("errors") or [])[:3])
        return (
            f"❌ 技能 '{skill_name}' 的 l0 格式校验未通过，测试已终止。\n"
            f"{errors}\n产物：{result.get('iteration_dir', '')}/l0.json"
        )
    if stage == "l1":
        l1 = result.get("l1") or {}
        summary = l1.get("summary") or {}
        return (
            f"❌ 技能 '{skill_name}' 的 l1 Trigger 测试未通过"
            f"（{summary.get('passed', 0)}/{summary.get('total', 0)}），测试已终止。\n"
            f"产物：{result.get('iteration_dir', '')}/l1.json"
        )
    if stage == "l2":
        l2 = result.get("l2") or {}
        issues = "；".join((l2.get("issues") or [])[:3])
        return (
            f"❌ 技能 '{skill_name}' 的 l2 CLI 工具检查未通过，测试已终止。\n"
            f"{issues}\n产物：{result.get('iteration_dir', '')}/l2.json"
        )
    return f"❌ 技能 '{skill_name}' 的测试未能启动：{result.get('error', '')}"


def _top_unique(items: list, limit: int = 3) -> list[str]:
    """去重并截取前几条，避免 l3 通知被重复建议撑爆。"""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _l3_advice(l3: dict) -> list[str]:
    """从 l3 用例里汇总审查员与 QA 裁判的建议，提醒 Agent 合并前先看报告。"""
    cases = l3.get("cases") or []
    review = next(
        (
            c.get("skill_review")
            for c in cases
            if isinstance(c.get("skill_review"), dict) and c.get("skill_review")
        ),
        {},
    )
    judge = next(
        (
            c.get("judge")
            for c in cases
            if isinstance(c.get("judge"), dict) and c.get("judge")
        ),
        {},
    )

    review_issues = list(review.get("issues") or [])
    judge_issues = list(judge.get("issues") or [])
    tool_data = judge.get("tool_usability") or {}
    tool_issues = list(tool_data.get("issues") or [])
    tool_items = [t for t in (tool_data.get("tools") or []) if isinstance(t, dict)]
    lines: list[str] = []

    score = review.get("overall_score")
    if score is not None:
        lines.append(f"内容审查：{score}/10，{len(review_issues)} 条问题")
    elif review_issues:
        lines.append(f"内容审查：{len(review_issues)} 条问题")
    if judge.get("task_success") is not None:
        lines.append(
            f"QA 裁判：task_success={str(bool(judge.get('task_success'))).lower()}"
        )
    if tool_items:
        schema_ok = all(
            isinstance(t.get("used"), bool) and isinstance(t.get("worked"), bool)
            for t in tool_items
        )
        if not schema_ok:
            lines.append("工具使用：裁判报告缺少 used/worked 字段，无法判断。")
        else:
            used = [t for t in tool_items if t.get("used")]
            broken = [
                str(t.get("name") or "") for t in tool_items if t.get("worked") is False
            ]
            tool_line = f"工具使用：{len(used)}/{len(tool_items)} 个被调用"
            if broken:
                tool_line += f"，异常：{'、'.join(broken)}"
            lines.append(tool_line)

    top = _top_unique(review_issues + judge_issues + tool_issues)
    if top:
        lines.append("主要建议：")
        lines.extend(f"- {item}" for item in top)
    elif score is not None:
        lines.append("报告未列出可执行建议，仍建议快速过一遍 skill_review。")
    return lines


def _l3_text(skill_name: str, result: dict) -> str:
    l3 = result.get("l3") or {}
    status = l3.get("status", "")
    iteration = result.get("iteration", 0)
    if status == "completed":
        summary = (l3.get("summary") or {}).get("with_skill") or {}
        pass_rate = (summary.get("pass_rate") or {}).get("mean", 0)
        tokens = (summary.get("tokens") or {}).get("mean", 0)
        time_seconds = (summary.get("time_seconds") or {}).get("mean", 0)
        total = l3.get("cases_total", 0)
        passed = l3.get("cases_passed", 0)
        lines = [
            f"🔔 技能 '{skill_name}' 的 l3 skill-eval 已完成！",
            f"用例 {passed}/{total} 通过（通过率 {pass_rate}），平均 {time_seconds}s / {tokens} tokens。",
        ]
        lines.extend(_l3_advice(l3))
        lines.append(
            f"完整报告：{result.get('iteration_dir', '')}/l3.json"
            "（cases[].skill_review / cases[].judge 内含逐条问题与建议）"
        )
        lines.append(
            "合并前请先读报告里的 issues 与建议，逐条判断是否需要改技能；"
            "l3 通过只代表用例达标，不等于没有质量问题。"
        )
        return "\n".join(lines)
    if status == "skipped":
        return (
            f"⚠️ 技能 '{skill_name}' 的 l3 已跳过：{l3.get('reason', '')}\n"
            f"结果：{result.get('iteration_dir', '')}/l3.json（iteration-{iteration}）"
        )
    if status == "error":
        return (
            f"❌ 技能 '{skill_name}' 的 l3 执行失败：{l3.get('reason', '')}\n"
            f"结果：{result.get('iteration_dir', '')}/l3.json（iteration-{iteration}）"
        )
    return f"l3 已按流水线结束（iteration-{iteration}）。"


def run_skill_precheck_background(
    workplace_id: str, skill_name: str, request_id: str = ""
):
    """提交后免审运行 l0 + l1 + l2；失败即终止，通过则等待 l3 审批。"""

    def _bg_task():
        try:
            result = runner.run_skill_pipeline(
                workplace_id, skill_name, run_l3_stage=False
            )
            if result.get("stopped_at") in ("l0", "l1", "l2") or not result.get("ok"):
                text = _stage_failure_text(skill_name, result)
                _update_request(request_id, "failed", text)
                _push(text)
                return

            if runner._has_skill_eval_graph():
                text = (
                    f"✅ 技能 '{skill_name}' 已通过 l0 格式校验、l1 Trigger 测试与 l2 CLI 工具检查。\n"
                    f"l3 skill-eval 盲测等待用户批准。\n"
                    f"产物：{result.get('iteration_dir', '')}"
                )
                _update_request(request_id, "pending", text)
            else:
                text = (
                    f"✅ 技能 '{skill_name}' 已通过 l0、l1 与 l2。\n"
                    f"⚠️ 本地未安装 skill_eval 图，l3 已跳过；如需完整盲测，"
                    f"请安装测试图后重新提交。\n"
                    f"产物：{result.get('iteration_dir', '')}"
                )
                _update_request(request_id, "l2_only", text)
            _push(text)
        except Exception as e:
            text = f"❌ 技能 '{skill_name}' 的 l0/l1/l2 测试运行崩溃: {e}"
            _update_request(request_id, "failed", text)
            _push(text)

    threading.Thread(
        target=_bg_task, daemon=True, name=precheck_thread_name(workplace_id)
    ).start()


def run_skill_eval_background(
    workplace_id: str,
    skill_name: str,
    main_session_id: str,
    new_iteration: bool = False,
):
    """后台运行 l3（审批链路）或完整流水线（极简 UI 手动运行）。

    new_iteration=True：新开一代，串行跑 l0 → l1 → l2 → l3。
    new_iteration=False：复用最近一代，仅跑 l3。
    """

    def _bg_task():
        try:
            if new_iteration:
                result = runner.run_skill_pipeline(
                    workplace_id, skill_name, run_l3_stage=True
                )
                if result.get("stopped_at") in ("l0", "l1", "l2"):
                    _push(_stage_failure_text(skill_name, result))
                    return
            else:
                result = runner.run_l3_only(workplace_id, skill_name)
            _push(_l3_text(skill_name, result))
        except Exception as e:
            _push(
                f"❌ 技能 '{skill_name}' (工作区: {workplace_id}) 的后台测试运行崩溃: {e}"
            )

    threading.Thread(
        target=_bg_task, daemon=True, name=eval_thread_name(workplace_id)
    ).start()


def _aggregate_results(results: list) -> tuple:
    """兼容旧入口；聚合逻辑见 runner._aggregate_results。"""
    return runner._aggregate_results(results)


def record_trace_meta(workplace_id: str, session_id: str) -> dict:
    """trace2skill 专用：把来源会话的 Token 快照合并进 evals/trace_to_skill.json。

    该快照即「无技能时的参照成本」，供后续人工对比技能带来的 token 变化。
    """
    if not workplace_id or not session_id:
        return {}

    skill_dir = find_skill_dir(
        os.path.join(AGENT_VM_DIR, "skill_workplace", workplace_id)
    )
    if not skill_dir:
        return {}

    data = {
        "session_id": session_id,
        "source": "trace2skill",
        "recorded_at": _now_iso(),
        "consumed_total": 0,
        "consumed_main": 0,
        "consumed_sub": 0,
        "window_token": 0,
        "max_token": 0,
    }
    try:
        from src.agent.session_store import SessionStore

        consumed = SessionStore.get_session_consumed_tokens(session_id) or {}
        data["consumed_total"] = int(consumed.get("total") or 0)
        data["consumed_main"] = int(consumed.get("main") or 0)
        data["consumed_sub"] = int(consumed.get("sub") or 0)
        data["window_token"] = int(
            SessionStore.get_session_window_token(session_id) or 0
        )
    except Exception:
        return {}
    try:
        from src.agent import get_agent_max_token

        data["max_token"] = int(get_agent_max_token() or 0)
    except Exception:
        pass

    return merge_trace(skill_dir, data)
