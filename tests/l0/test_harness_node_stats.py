"""单节点执行统计（SPEC-060 AC-13）。

Task 在累计总 token / 总耗时的同时，按 node_id 记一份独立账，
供 skill-eval 只读取执行工人（nd_agent_exec）的用量与耗时。
"""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

from src.harness.node.extensions.agent_loop.node import Node
from src.harness.process import Task


def _make_task() -> Task:
    task = Task.__new__(Task)
    task.node_stats = {}
    task.total_tokens = 0
    task.execution_time = 0.0
    task._lock = threading.Lock()
    return task


def test_add_node_tokens_keeps_total_and_node_scoped_ledgers():
    """SPEC-060 AC-13：总账与节点账同时累加，节点账互不串味。"""
    task = _make_task()
    task.add_node_tokens("nd_agent_exec", 10)
    task.add_node_tokens("nd_agent_eval", 4)
    task.add_node_tokens("nd_agent_exec", 6)

    assert task.total_tokens == 20
    assert task.get_node_stats("nd_agent_exec") == {
        "tokens": 16,
        "execution_time": 0.0,
        "runs": 0,
    }
    assert task.get_node_stats("nd_agent_eval")["tokens"] == 4
    assert task.get_node_stats("missing") == {}


def test_record_node_time_accumulates_duration_and_runs():
    """SPEC-060 AC-13：节点耗时可多次累加，并记录执行次数。"""
    task = _make_task()
    task.record_node_time("nd_agent_exec", 1.5)
    task.record_node_time("nd_agent_exec", 0.5)

    stats = task.get_node_stats("nd_agent_exec")
    assert stats["execution_time"] == 2.0
    assert stats["runs"] == 2


def test_execute_node_wrapper_records_node_time():
    """SPEC-060 AC-13：节点包装器在成功/失败后都记录该节点耗时。"""
    task = _make_task()
    task._build_node_inputs = lambda node_id: {}
    task._save_node_outputs = lambda node_id, result: None

    class SlowNode:
        async def execute(self, inputs, context=None):
            await asyncio.sleep(0.02)
            return {}

    asyncio.run(task._execute_node_wrapper("nd_agent_exec", SlowNode()))

    stats = task.get_node_stats("nd_agent_exec")
    assert stats["runs"] == 1
    assert stats["execution_time"] >= 0.02


def test_agent_loop_attributes_usage_to_its_own_node():
    """SPEC-060 AC-13：agent_loop 的 token 记到当前节点，而不是只记总账。"""
    recorded = {}

    class Context:
        total_tokens = 0

        def add_node_tokens(self, node_id, tokens):
            recorded["node_id"] = node_id
            self.total_tokens += tokens

    node = Node.__new__(Node)
    node.node_id = "nd_agent_eval"

    response = SimpleNamespace(usage=SimpleNamespace(total_tokens=12))
    node._accumulate_tokens(Context(), response)

    assert recorded == {"node_id": "nd_agent_eval"}
