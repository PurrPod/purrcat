"""Skill 测试后台入口（SPEC-060）。

提交测试时先跑 l0 + l1 + l2（免审）；通过后等待用户批准 l3；极简 UI 手动运行则
在新一代里串行跑完 l0 → l1 → l2 → l3。所有阶段结果由 runner 落盘为结构化 JSON。
"""

import os
import threading

from src.utils.config import AGENT_VM_DIR

from src.evolve.common.report import now_iso as _now_iso
from src.evolve.skill import runner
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


def _l3_text(skill_name: str, result: dict) -> str:
    l3 = result.get("l3") or {}
    status = l3.get("status", "")
    iteration = result.get("iteration", 0)
    if status == "completed":
        summary = (l3.get("summary") or {}).get("with_skill") or {}
        pass_rate = (summary.get("pass_rate") or {}).get("mean", 0)
        tokens = (summary.get("tokens") or {}).get("mean", 0)
        time_seconds = (summary.get("time_seconds") or {}).get("mean", 0)
        return (
            f"🔔 技能 '{skill_name}' 的 l3 skill-eval 已完成！\n"
            f"用例通过率 {pass_rate}，平均 {time_seconds}s / {tokens} tokens。\n"
            f"结果：{result.get('iteration_dir', '')}/l3.json（iteration-{iteration}）"
        )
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
        target=_bg_task, daemon=True, name=f"SkillPrecheck_{workplace_id}"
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
        target=_bg_task, daemon=True, name=f"SkillEval_{workplace_id}"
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
