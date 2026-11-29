"""派发入口必须显式向 Task 传入来源（SPEC-048 AC-3）。"""

from __future__ import annotations

import ast

DISPATCHERS = {
    "src/server/api/task.py": "task_source_for_ui",
    "src/tool/task/task_operations.py": "AGENT",
    "src/server/acp/dispatch.py": "SENSOR",
    "src/evolve/skill/runner.py": "EVOLVE",
}


def _task_calls(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name == "Task":
            yield node


def test_task_creation_sites_declare_source(repo_root):
    for rel, expected in DISPATCHERS.items():
        tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"))
        calls = list(_task_calls(tree))
        assert calls, f"{rel} 未创建 Task"
        for call in calls:
            source_kw = next((kw for kw in call.keywords if kw.arg == "source"), None)
            assert source_kw is not None, (
                f"{rel}:{call.lineno} 创建 Task 未显式传 source"
            )
            value = source_kw.value
            if expected == "task_source_for_ui":
                # REST 入口按插件 id 动态生成 ui:<id>，未传时回落 user
                assert (
                    isinstance(value, ast.Call)
                    and getattr(value.func, "id", "") == expected
                ), f"{rel}:{call.lineno} source 应经 task_source_for_ui 生成"
                continue
            assert isinstance(value, ast.Attribute) and value.attr == expected, (
                f"{rel}:{call.lineno} source 应为 TaskSource.{expected}"
            )
