"""记忆压缩的提示词、总结提取与历史重建（SPEC-006）。"""

from __future__ import annotations

import datetime
import json

from types import SimpleNamespace

from src.agent.memory_ops import maybe_update_memo
from src.agent.compression import (
    AUTO_COMPRESS_PERCENT,
    COMPRESSION_INSTRUCTION,
    SUMMARY_FALLBACK,
    compression_prompt,
    extract_memo_summary,
    rebuild_main_history,
    run_summary_attempts,
    should_auto_compress,
)


def _memo_response(payload, content=""):
    message = SimpleNamespace(
        content=content,
        tool_calls=[
            SimpleNamespace(
                function=SimpleNamespace(
                    name="Memo", arguments=json.dumps(payload, ensure_ascii=False)
                )
            )
        ],
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_memo_compact_triggers_forced_compression():
    calls = []
    agent = SimpleNamespace(
        force_compress_memory=lambda reason="manual": calls.append(reason)
    )

    maybe_update_memo(agent, "Memo", {"action": "compact"})
    maybe_update_memo(agent, "Memo", {"action": "get_budget"})

    assert calls == ["manual"]


def test_should_auto_compress_at_90_percent():
    assert AUTO_COMPRESS_PERCENT == 90
    assert not should_auto_compress(899, 1000)
    assert should_auto_compress(900, 1000)
    assert should_auto_compress(1000, 1000)
    assert not should_auto_compress(0, 0)


def test_run_agent_loop_compresses_before_epoch():
    from src.agent import lifecycle

    calls = []
    agent = SimpleNamespace(
        _check_and_fix_toolchain=lambda: None,
        _inject_hook_results=lambda *a, **k: None,
        _get_current_interaction_id=lambda: 7,
        _truncate_memory_if_needed=lambda: calls.append("compress"),
        _run_epoch=lambda *a, **k: (calls.append("epoch"), "break")[1],
    )

    assert lifecycle.run_agent_loop(agent, 7) is False
    assert calls == ["compress", "epoch"]


def test_compression_instruction_uses_handoff_prompt():
    assert "CONTEXT CHECKPOINT COMPACTION" in COMPRESSION_INSTRUCTION
    assert "type='short_term'" in COMPRESSION_INSTRUCTION
    assert "Current progress and key decisions made" in COMPRESSION_INSTRUCTION
    assert "quoted verbatim" in COMPRESSION_INSTRUCTION
    assert "original user goal" in COMPRESSION_INSTRUCTION
    assert "Files involved" in COMPRESSION_INSTRUCTION
    assert "importance and any notes" in COMPRESSION_INSTRUCTION
    assert "keep only this summary as the old context" in COMPRESSION_INSTRUCTION


def test_agent_loop_compaction_archives_raw_history_and_rebuilds(tmp_path, monkeypatch):
    import asyncio

    from src.harness.node.extensions.agent_loop import node as node_mod

    node = node_mod.Node("n1", {})
    context = SimpleNamespace(
        checkpoint_dir=str(tmp_path),
        task_name="task",
        task_id="task_1",
        core="model_x",
        model=SimpleNamespace(chat=lambda **kwargs: None),
    )
    handler = SimpleNamespace(
        execute=lambda *args, **kwargs: [{"inject_prompt": "SYS"}]
    )
    messages = [
        {"role": "user", "content": "old request"},
        {"role": "assistant", "content": "old answer"},
    ]
    monkeypatch.setattr(
        node_mod, "run_summary_attempts", lambda *args, **kwargs: "交接摘要"
    )
    monkeypatch.setattr(node, "_update_global_memo", lambda data: None)

    new_messages = asyncio.run(
        node._compact_memory(handler, context, messages, reason="manual")
    )

    assert [m["role"] for m in new_messages] == ["system", "user"]
    assert new_messages[0]["content"] == "SYS"
    summary_event = json.loads(new_messages[1]["content"])["events"][0]
    assert summary_event["content"] == "【历史记忆总结】\n交接摘要"

    archives = list((tmp_path / "nodes" / "n1" / "archives").glob("*.json"))
    assert len(archives) == 1
    assert json.loads(archives[0].read_text(encoding="utf-8"))["history"] == messages

    memory_path = tmp_path / "nodes" / "n1" / "memory.jsonl"
    rewritten = [
        json.loads(line)
        for line in memory_path.read_text(encoding="utf-8").splitlines()
    ]
    assert rewritten == new_messages


def test_extract_memo_summary_reads_short_term_content():
    text, valid = extract_memo_summary(
        _memo_response({"action": "add", "type": "short_term", "content": " 交接摘要 "})
        .choices[0]
        .message
    )

    assert valid is True
    assert text == "交接摘要"


def test_extract_memo_summary_accepts_any_add_content():
    text, valid = extract_memo_summary(
        _memo_response({"action": "add", "type": "event", "content": "事件"})
        .choices[0]
        .message
    )

    assert valid is True
    assert text == "事件"


def test_extract_memo_summary_requires_add_with_content():
    message = _memo_response({"action": "search", "content": "x"}).choices[0].message

    assert extract_memo_summary(message) == (None, False)


def test_extract_memo_summary_ignores_other_tools_and_bad_json():
    other = SimpleNamespace(
        content="",
        tool_calls=[
            SimpleNamespace(function=SimpleNamespace(name="Bash", arguments="{}"))
        ],
    )
    broken = SimpleNamespace(
        content="",
        tool_calls=[
            SimpleNamespace(function=SimpleNamespace(name="Memo", arguments="{"))
        ],
    )

    assert extract_memo_summary(other) == (None, False)
    assert extract_memo_summary(broken) == (None, False)


def test_maybe_update_memo_caches_short_term_and_event(monkeypatch):
    from src.agent import memory_ops

    monkeypatch.setattr(
        memory_ops.SessionStore,
        "save_global_memo",
        classmethod(lambda cls, memo: None),
    )
    agent = SimpleNamespace(
        memo=[],
        name="m",
        window_token=0,
        _truncate_memory_if_needed=lambda force=False: None,
    )

    maybe_update_memo(
        agent, "Memo", {"action": "add", "type": "event", "content": "事件"}
    )
    assert agent.memo == [{"event": "事件"}]

    maybe_update_memo(
        agent, "Memo", {"action": "add", "type": "short_term", "content": "交接"}
    )
    assert agent.memo[-1] == {"short_term": "交接"}

    maybe_update_memo(
        agent,
        "Memo",
        {"action": "add", "type": "event", "content": ["事件A", "事件B"]},
    )
    assert agent.memo[-1] == {"event": ["事件A", "事件B"]}

    maybe_update_memo(
        agent,
        "Memo",
        {"action": "add", "type": "short_term", "content": ["摘要A", "摘要B"]},
    )
    assert agent.memo[-1] == {"short_term": ["摘要A", "摘要B"]}


def test_compression_prompt_is_system_event():
    message = compression_prompt("总结", now=datetime.datetime(2026, 1, 2, 3, 4, 5))

    event = json.loads(message["content"])["events"][0]
    assert event == {"type": "system", "time": "01-02 03:04:05", "content": "总结"}


def test_summary_attempts_stops_on_first_valid_memo():
    calls = []

    def chat(messages):
        calls.append(messages)
        return _memo_response(
            {"action": "add", "type": "short_term", "content": "总结"}
        )

    messages = [{"role": "system", "content": "s"}]
    summary = run_summary_attempts(
        chat,
        messages,
        instruction="压缩",
        warning_text=lambda attempt: f"警告{attempt}",
        fallback_text=SUMMARY_FALLBACK,
        warning_prefix="[Warn.Test]",
        error_prefix="[Error.Test]",
    )

    assert summary == "总结"
    assert len(calls) == 1
    assert len(messages) == 2


def test_summary_attempts_retries_with_warning_then_succeeds():
    attempts = []

    def chat(messages):
        attempts.append(len(messages))
        if len(attempts) == 1:
            return _memo_response({"action": "search", "content": None})
        return _memo_response(
            {"action": "add", "type": "short_term", "content": "补上"}
        )

    messages = []
    summary = run_summary_attempts(
        chat,
        messages,
        instruction="压缩",
        warning_text=lambda attempt: f"警告{attempt}",
        fallback_text=SUMMARY_FALLBACK,
        warning_prefix="[Warn.Test]",
        error_prefix="[Error.Test]",
    )

    assert summary == "补上"
    assert len(attempts) == 2
    # 压缩指令 + 第一次失败后的警告
    assert len(messages) == 2


def test_summary_attempts_falls_back_to_response_content():
    def chat(messages):
        return _memo_response({"action": "search"}, content="模型直接给了总结")

    summary = run_summary_attempts(
        chat,
        [],
        instruction="压缩",
        warning_text=lambda attempt: "警告",
        fallback_text=SUMMARY_FALLBACK,
        warning_prefix="[Warn.Test]",
        error_prefix="[Error.Test]",
        max_retries=1,
    )

    assert summary == "模型直接给了总结"


def test_summary_attempts_network_error_uses_fallback():
    def chat(messages):
        raise RuntimeError("网络断了")

    summary = run_summary_attempts(
        chat,
        [],
        instruction="压缩",
        warning_text=lambda attempt: "警告",
        fallback_text=SUMMARY_FALLBACK,
        warning_prefix="[Warn.Test]",
        error_prefix="[Error.Test]",
    )

    assert summary == SUMMARY_FALLBACK


def test_rebuild_main_history_keeps_only_system_and_summary():
    history = rebuild_main_history(
        "新系统提示", "总结内容", now=datetime.datetime(2026, 1, 2, 3, 4, 5)
    )

    assert [m["role"] for m in history] == ["system", "user"]
    assert history[0]["content"] == "新系统提示"
    summary_event = json.loads(history[1]["content"])["events"][0]
    assert summary_event["content"] == "【历史记忆总结】\n总结内容"
