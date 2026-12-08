"""Dreaming：由记忆管理员定期整理用户画像（SPEC-050）。

只注入全量画像与 FileSystem / Memo 两个工具，不允许写文件或接触其它工具。
"""

from __future__ import annotations

import copy
import inspect
import json
import threading
import time
import traceback
from datetime import datetime, timedelta

from src.memory.settings import get_memory_settings, read_memory_state
from src.memory.settings import save_memory_settings, update_memory_state
from src.memory.reuse import LOW_REUSE_THRESHOLD
from src.memory.purrmemo.core.clock import now_iso, parse_iso
from src.utils.config import SESSIONS_DIR

STATE_LAST_RUN = "last_dreaming_at"
STATE_LAST_SUMMARY = "last_dreaming_summary"

DREAMING_INTERVAL = timedelta(days=1)
SCHEDULER_TICK_SECONDS = 300
MAX_TURNS = 40
MAX_TOOL_RESULT_TOKENS = 6000
MAX_CONTEXT_TOKENS = 300_000
ADMIN_REMARK = "dreaming 整理"
MAX_REMARK_CHARS = 300

_running = False
_run_lock = threading.Lock()
_cancel_event: threading.Event | None = None
_scheduler_started = False


# ── 状态与开关 ──
def _next_due_at(last_run: str | None, enabled: bool) -> str | None:
    if not enabled:
        return None
    if not last_run:
        return now_iso()
    try:
        return (parse_iso(last_run) + DREAMING_INTERVAL).isoformat()
    except ValueError:
        return now_iso()


def get_dreaming_status() -> dict:
    settings = get_memory_settings()
    state = read_memory_state()
    enabled = bool(settings.get("dreaming_enabled"))
    last_run = state.get(STATE_LAST_RUN) or None
    return {
        "enabled": enabled,
        "running": _running,
        "cancelling": bool(_cancel_event is not None and _cancel_event.is_set()),
        "last_dreaming_at": last_run,
        "last_summary": state.get(STATE_LAST_SUMMARY) or "",
        "next_due_at": _next_due_at(last_run, enabled),
    }


def cancel_dreaming() -> dict:
    """请求中止正在运行的 Dreaming；未运行时返回 cancelled=False。"""
    with _run_lock:
        if not _running or _cancel_event is None:
            return {"cancelled": False, "reason": "not_running"}
        _cancel_event.set()
    return {"cancelled": True}


def set_dreaming_enabled(enabled: bool) -> dict:
    """开启时若无历史记录，以当前时间作为每日周期起点。"""
    enabled = bool(enabled)
    current = get_memory_settings()
    save_memory_settings({**current, "dreaming_enabled": enabled})

    if enabled and not read_memory_state().get(STATE_LAST_RUN):
        update_memory_state({STATE_LAST_RUN: now_iso()})
    return get_dreaming_status()


def _is_due(last_run: str | None, now: datetime | None = None) -> bool:
    if not last_run:
        return True
    try:
        return (now or datetime.now()) - parse_iso(last_run) >= DREAMING_INTERVAL
    except ValueError:
        return True


# ── 提示词 ──
def build_dreaming_prompt(
    profiles: list[dict],
    low_events: list[dict] | None = None,
    sessions_dir: str = SESSIONS_DIR,
) -> str:
    if profiles:
        profile_rows = "\n".join(
            f"- id={item.get('profile_id')} | content={item.get('content')}"
            f" | 备注={item.get('remark')} | 记录于={item.get('created_at')}"
            for item in profiles
        )
    else:
        profile_rows = "（当前没有用户画像）"

    if low_events:
        event_rows = "\n".join(
            f"- id={item.get('event_id')} | content={item.get('content')}"
            f" | 复用度={float(item.get('reuse_score') or 0):.2f}"
            f" | 备注={item.get('remark')} | 记录于={item.get('created_at')}"
            for item in low_events
        )
    else:
        event_rows = "（没有需要清理的低复用度事件）"

    return (
        "你是 PurrCat 的记忆管理员，负责整理“用户画像库”和“低复用度事件”。\n"
        "你的任务：发现画像之间的冲突、过时或冗余，并判断长期无人检索的事件是否值得保留。\n\n"
        "一、当前用户画像全量（id / content / 备注 / 记录时间）：\n"
        f"{profile_rows}\n\n"
        "二、当前复用度低于 0.1 的事件（最多注入 100 条；id / content / 复用度 / 备注 / 记录时间）：\n"
        f"{event_rows}\n\n"
        f"会话记录根目录：{sessions_dir}\n"
        "目录结构：每个 session_xxx/ 下通常有 main.json、meta.json；压缩历史在 archives/，"
        "分支在 sub_*.json。main.json 是格式化后的 JSON 消息数组，每条消息有 role 与 content。\n"
        "画像或事件备注里的 session_xxx 就是对应会话目录名，可据此定位来源。\n\n"
        "工作方法：\n"
        "1. 先逐条检查画像，找出互相矛盾、明显过时或表达重复的条目。\n"
        "2. 再逐条检查低复用度事件，判断它是否仍有长期记忆价值。\n"
        "3. 需要证据时，直接把画像/事件的 content 原句作为 pattern，用 "
        'FileSystem(action="search", path="会话根目录", pattern="content 原句") 搜索；'
        "content 本来就是 Agent 调用 Memo 时的参数，通常能直接命中。"
        "返回格式为 相对路径:行号:内容。\n"
        '4. 再用 FileSystem(action="read", path="绝对文件路径", offset=行号-20, limit=40) '
        "查看上下文，确认事情原委。\n"
        "5. 确认后只通过 Memo 修改记忆（画像的 add/update 必须带 remark 说明证据来源，"
        "写成 session_xxx 或能定位结论的原文摘录）：\n"
        '   - 画像合并或改写：Memo(action="update", record_id="prf_xxx", '
        'content="新的单句事实", remark="session_xxx:证据摘录")\n'
        '   - 冗余画像删除：Memo(action="delete", record_id="prf_xxx")\n'
        '   - 新增画像：Memo(action="add", type="user_profile", content="新的单句事实", '
        'remark="session_xxx:证据摘录")\n'
        '   - 事件无价值：Memo(action="delete", record_id="evt_xxx")\n'
        "   - 事件仍有价值：改写 content 使其更容易被检索命中，"
        '然后 Memo(action="update", record_id="evt_xxx", content="新的单句事件")，'
        "系统会把复用度重置为 0.6。\n"
        "6. 没有明确证据时不要修改；不要写任何文件；不要动短期记忆。\n"
        "7. 画像主语必须是“用户”，只写用户本人的长期稳定身份、偏好与习惯；"
        "其它记忆不要写入用户画像库。画像每条只保留一个稳定事实，一句话、不超过 40 字；"
        "事件一条一件、不超过 60 字，写清场景、具体动作与结论，"
        "让没看过原会话的 Agent 也能理解。\n"
        "8. 完成后用一句话总结：检查画像/事件多少条，修改/删除/新增多少条。"
    )


# ── 工具 ──
def _tool_schemas() -> list[dict]:
    from src.tool.filesystem.schema import FILESYSTEM_TOOL_SCHEMA
    from src.tool.memo.schema import MEMO_TOOL_SCHEMA

    fs_schema = copy.deepcopy(FILESYSTEM_TOOL_SCHEMA)
    fs_params = fs_schema["function"]["parameters"]["properties"]
    fs_params["action"]["enum"] = ["list", "read", "search", "glob"]
    fs_params["action"]["description"] = "只读操作：list, read, search, glob"

    memo_schema = copy.deepcopy(MEMO_TOOL_SCHEMA)
    memo_fn = memo_schema["function"]
    memo_fn["description"] = (
        "整理记忆：update=改写画像或事件，delete=删除画像或冗余事件，add=新增画像。"
        "事件 update 会把复用度重置为 0.6。"
    )
    memo_props = memo_fn["parameters"]["properties"]
    memo_props["action"]["enum"] = ["add", "update", "delete"]
    memo_props["action"]["description"] = (
        "操作类型：update=按 record_id 改写内容，delete=按 record_id 删除记录，"
        "add=新增画像（需 type=user_profile 与 content）"
    )
    memo_props["record_id"]["description"] = (
        "记录 ID（action=update/delete 时必填），形如 prf_xxx 或 evt_xxx。"
    )
    memo_props["content"]["description"] = (
        "正文（action=add/update 时必填）。update 只接受单条字符串；"
        "画像主语必须是“用户”，只写用户本人的长期稳定信息，其它记忆不要写入用户画像库；"
        "画像每条一句话、不超过 40 字；"
        "事件一条一件、不超过 60 字，写清场景、具体动作与结论，"
        "让没看过原会话的 Agent 也能理解。"
    )
    memo_props["remark"] = {
        "type": "string",
        "description": (
            "证据来源（action=add/update 画像时必填），"
            "例如 session_xxx，或能定位结论的原文摘录。"
        ),
    }
    return [fs_schema, memo_schema]


def _text(result) -> str:
    if isinstance(result, dict):
        return str(result.get("content", ""))
    return str(result)


def _admin_remark(args: dict) -> str | None:
    """取管理员传入的证据来源；缺失或非法时返回 None。"""
    remark = args.get("remark")
    if not isinstance(remark, str) or not remark.strip():
        return None
    return remark.strip()[:MAX_REMARK_CHARS]


def _admin_memo(args: dict, store) -> dict:
    from src.tool.utils.format import error_response, text_response

    action = str(args.get("action") or "").strip().lower()
    content = args.get("content")
    record_id = str(args.get("record_id") or "").strip()
    record_type = str(args.get("type") or "user_profile").strip().lower()
    remark = _admin_remark(args)

    if action == "add":
        if record_type != "user_profile":
            return error_response("Dreaming 只允许新增用户画像", "参数错误")
        if not remark:
            return error_response("新增画像需要 remark 说明证据来源", "参数错误")
        items = [content] if isinstance(content, str) else content
        if not isinstance(items, list):
            return error_response("content 必须是字符串或字符串数组", "参数错误")
        added: list[str] = []
        skipped = 0
        for item in items:
            if not isinstance(item, str) or not item.strip():
                continue
            record = store.add_profile(item.strip(), session_id=None, remark=remark)
            if record.get("is_new"):
                added.append(record.get("profile_id", ""))
            else:
                skipped += 1
        if not added and not skipped:
            return error_response("没有可写入的画像内容", "参数错误")
        message = f"已新增画像 {len(added)} 条"
        if skipped:
            message += f"；{skipped} 条内容已存在，跳过"
        return text_response(message)

    if action == "update":
        if not record_id.startswith(("prf_", "evt_")):
            return error_response("update 只允许修改画像或事件", "参数错误")
        if not isinstance(content, str) or not content.strip():
            return error_response("update 需要提供单条 content", "参数错误")
        try:
            if record_id.startswith("evt_"):
                record = store.update_event(
                    record_id,
                    content.strip(),
                    remark=ADMIN_REMARK,
                    reset_reuse=True,
                )
            else:
                if not remark:
                    return error_response(
                        "修改画像需要 remark 说明证据来源", "参数错误"
                    )
                record = store.update_profile(record_id, content.strip(), remark=remark)
        except ValueError as exc:
            return error_response(str(exc), "记忆更新失败")
        if not record:
            return error_response(f"未找到记录: {record_id}", "记录不存在")
        label = "事件" if record_id.startswith("evt_") else "画像"
        return text_response(f"已更新{label} {record_id}")

    if action == "delete":
        if not record_id.startswith(("prf_", "evt_")):
            return error_response("delete 只允许删除画像或事件", "参数错误")
        if not store.delete_record(record_id):
            return error_response(f"未找到记录: {record_id}", "记录不存在")
        label = "事件" if record_id.startswith("evt_") else "画像"
        return text_response(f"已删除{label} {record_id}")

    return error_response(f"Dreaming 不支持 action={action}", "参数错误")


def _dispatch_tool(name: str, args: dict, store) -> str:
    if name == "FileSystem":
        # 走统一工具路由，复用其输出 token 上限与超长落盘机制
        from src.tool.utils.route import dispatch_tool

        raw = dispatch_tool("filesystem", args, available_tokens=MAX_TOOL_RESULT_TOKENS)
        try:
            return str(json.loads(raw).get("content", ""))
        except (TypeError, ValueError):
            return str(raw)
    if name == "Memo":
        return _text(_admin_memo(args, store))
    return f"未知工具: {name}"


def _cap_tool_result(text: str) -> str:
    """限制单次工具输出，避免大文件命中把管理员上下文撑爆。"""
    from src.tool.utils.token_limit import count_tokens, truncate_to_tokens

    if count_tokens(text) <= MAX_TOOL_RESULT_TOKENS:
        return text
    clipped = truncate_to_tokens(text, MAX_TOOL_RESULT_TOKENS)
    return clipped + "\n[工具输出过大，已截断；请缩小搜索范围或读取窗口]"


# ── 管理员循环 ──
def _is_cancelled(cancel_event) -> bool:
    return cancel_event is not None and cancel_event.is_set()


def _cancelled_result(tool_calls: int = 0) -> dict:
    return {"tool_calls": tool_calls, "summary": "Dreaming 已取消", "cancelled": True}


def _chat(model, messages: list, tools: list, cancel_event):
    """调用模型；测试替身可能不接受 cancel_event，按签名决定是否传入。"""
    if cancel_event is None:
        return model.chat(messages=messages, tools=tools)
    try:
        accepts = "cancel_event" in inspect.signature(model.chat).parameters
    except (TypeError, ValueError):
        accepts = False
    if accepts:
        return model.chat(messages=messages, tools=tools, cancel_event=cancel_event)
    return model.chat(messages=messages, tools=tools)


def _run_agent(model, store, cancel_event=None) -> dict:
    profiles = store.all_profiles()
    low_events = store.list_low_reuse_events(threshold=LOW_REUSE_THRESHOLD)
    if not profiles and not low_events:
        return {"tool_calls": 0, "summary": "没有需要整理的画像或低复用度事件"}
    if _is_cancelled(cancel_event):
        return _cancelled_result()

    from src.tool.utils.token_limit import count_tokens

    prompt = build_dreaming_prompt(profiles, low_events)
    user_text = "开始本次 Dreaming。只处理有明确证据的画像与低复用度事件。"
    used_tokens = count_tokens(prompt) + count_tokens(user_text)
    if used_tokens > MAX_CONTEXT_TOKENS:
        return {
            "tool_calls": 0,
            "summary": "注入的画像或低复用度事件过多，已跳过本次 Dreaming",
        }

    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": user_text},
    ]
    tools = _tool_schemas()
    tool_calls = 0
    final_text = ""

    for _ in range(MAX_TURNS):
        if _is_cancelled(cancel_event):
            return _cancelled_result(tool_calls)
        if used_tokens > MAX_CONTEXT_TOKENS:
            final_text = "Dreaming 上下文超出预算，已提前结束；请缩小注入范围。"
            break
        try:
            response = _chat(model, messages, tools, cancel_event)
        except InterruptedError:
            return _cancelled_result(tool_calls)
        msg = response.choices[0].message
        assistant = {"role": "assistant", "content": msg.content or ""}
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning is None and hasattr(msg, "model_dump"):
            reasoning = msg.model_dump().get("reasoning_content")
        if reasoning is not None:
            assistant["reasoning_content"] = reasoning

        used_tokens += count_tokens(msg.content or "")
        if reasoning:
            used_tokens += count_tokens(str(reasoning))

        calls = getattr(msg, "tool_calls", None) or []
        if calls:
            assistant["tool_calls"] = [
                {
                    "id": call.id,
                    "type": call.type,
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in calls
            ]
            for call in calls:
                used_tokens += count_tokens(call.function.arguments or "")
        messages.append(assistant)

        if not calls:
            final_text = (msg.content or "").strip()
            break
        if used_tokens > MAX_CONTEXT_TOKENS:
            final_text = "Dreaming 上下文超出预算，已提前结束；请缩小注入范围。"
            break

        for call in calls:
            if _is_cancelled(cancel_event):
                return _cancelled_result(tool_calls)
            tool_calls += 1
            try:
                args = json.loads(call.function.arguments or "{}")
                result = _dispatch_tool(call.function.name, args, store)
            except Exception as exc:
                result = f"执行失败: {exc}"
            result = _cap_tool_result(result)
            used_tokens += count_tokens(result)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )

    return {"tool_calls": tool_calls, "summary": final_text}


def _has_material(store) -> bool:
    if store.count_profiles() > 0:
        return True
    return bool(store.list_low_reuse_events(threshold=LOW_REUSE_THRESHOLD, limit=1))


def run_dreaming_once(model=None, store=None, cancel_event=None) -> dict:
    """同步执行一次 Dreaming；供手动触发、调度器与测试共用。"""
    global _running, _cancel_event
    with _run_lock:
        if _running:
            return {"started": False, "reason": "running"}
        _running = True
        _cancel_event = cancel_event or threading.Event()
        cancel_event = _cancel_event

    try:
        from src.memory import get_store

        target_store = store or get_store()
        if not _has_material(target_store):
            summary = "没有需要整理的画像或低复用度事件"
            update_memory_state(
                {STATE_LAST_RUN: now_iso(), STATE_LAST_SUMMARY: summary}
            )
            return {"started": True, "summary": summary, "tool_calls": 0}

        if model is None:
            from src.model import AgentModel

            model = AgentModel(task_id="memory_dreaming")

        result = _run_agent(model, target_store, cancel_event)
        summary = result.get("summary") or (
            f"完成整理，共调用工具 {result.get('tool_calls', 0)} 次"
        )
        update_memory_state({STATE_LAST_RUN: now_iso(), STATE_LAST_SUMMARY: summary})
        return {
            "started": True,
            "summary": summary,
            "tool_calls": result["tool_calls"],
            "cancelled": bool(result.get("cancelled")),
        }
    finally:
        with _run_lock:
            _cancel_event = None
            _running = False


def trigger_dreaming() -> dict:
    """后台启动一次 Dreaming；正在运行时返回 busy。"""
    global _running, _cancel_event
    with _run_lock:
        if _running:
            return {"started": False, "reason": "running"}
        _running = True
        _cancel_event = threading.Event()
        cancel_event = _cancel_event

    def _worker():
        try:
            from src.memory import get_store

            store = get_store()
            if not _has_material(store):
                summary = "没有需要整理的画像或低复用度事件"
                update_memory_state(
                    {STATE_LAST_RUN: now_iso(), STATE_LAST_SUMMARY: summary}
                )
                print(f"[Info][Dreaming] {summary}")
                return

            from src.model import AgentModel

            result = _run_agent(
                AgentModel(task_id="memory_dreaming"), store, cancel_event
            )
            summary = result.get("summary") or (
                f"完成整理，共调用工具 {result.get('tool_calls', 0)} 次"
            )
            update_memory_state(
                {STATE_LAST_RUN: now_iso(), STATE_LAST_SUMMARY: summary}
            )
            print(f"[Info][Dreaming] {summary}")
        except Exception as exc:
            if _is_cancelled(cancel_event):
                summary = "Dreaming 已取消"
                update_memory_state(
                    {STATE_LAST_RUN: now_iso(), STATE_LAST_SUMMARY: summary}
                )
                print(f"[Info][Dreaming] {summary}")
            else:
                traceback.print_exc()
                print(f"[Error][Dreaming] Run failed: {exc}")
                update_memory_state(
                    {
                        STATE_LAST_RUN: now_iso(),
                        STATE_LAST_SUMMARY: f"Dreaming 执行失败：{exc}",
                    }
                )
        finally:
            with _run_lock:
                _cancel_event = None
                _running = False

    threading.Thread(target=_worker, daemon=True, name="memory-dreaming").start()
    return {"started": True}


# ── 每日调度 ──
def _scheduler_loop() -> None:
    while True:
        try:
            status = get_dreaming_status()
            if (
                status["enabled"]
                and not status["running"]
                and _is_due(status["last_dreaming_at"])
            ):
                trigger_dreaming()
        except Exception:
            traceback.print_exc()
        time.sleep(SCHEDULER_TICK_SECONDS)


def start_dreaming_scheduler() -> bool:
    global _scheduler_started
    if _scheduler_started:
        return False
    _scheduler_started = True
    threading.Thread(
        target=_scheduler_loop, daemon=True, name="memory-dreaming-scheduler"
    ).start()
    return True
