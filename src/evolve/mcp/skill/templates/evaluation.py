"""MCP 自测脚本：通过官方 Client 走协议层，不直接调用内部函数。

SDK v2（协议 2026-07-28）的 `Client(mcp)` 会在进程内完成 tools/list 与
tools/call 分发，因此既能验证工具 schema，也能验证 is_error / structuredContent
等协议结果，不再依赖 `_tool_manager` 这类私有 API。
"""

import json
import os
import sys

import anyio

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import server  # noqa: F401  确保 tools/* 已注册
from app import mcp

from mcp import Client
from mcp.types import TextContent

OUTPUT_DIR = "evals/outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def _is_empty(v):
    if v is None:
        return True
    if isinstance(v, bool):
        return False
    if isinstance(v, (list, dict, str)) and len(v) == 0:
        return True
    return False


def _text_of(result) -> str:
    parts = []
    for block in result.content or []:
        if isinstance(block, TextContent):
            parts.append(block.text)
    return "\n".join(parts)


def _payload_of(result):
    """优先返回结构化结果；没有时回退到文本内容。"""
    if getattr(result, "structured_content", None) is not None:
        return result.structured_content
    return _text_of(result)


def _contains(payload, expected) -> bool:
    if isinstance(payload, str):
        return str(expected) in payload
    try:
        return str(expected) in json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(expected) in str(payload)


def _dump_tool(tool) -> dict:
    annotations = getattr(tool, "annotations", None)
    return {
        "name": tool.name,
        "title": getattr(tool, "title", None),
        "description": tool.description,
        "inputSchema": getattr(tool, "input_schema", None) or {"type": "object"},
        "outputSchema": getattr(tool, "output_schema", None),
        "annotations": (
            annotations.model_dump(exclude_none=True)
            if hasattr(annotations, "model_dump")
            else None
        ),
    }


async def main():
    with open("evals/evals.json", "r", encoding="utf-8") as f:
        evals = json.load(f)
    executions = evals.get("executions", [])

    async with Client(mcp) as client:
        listed = await client.list_tools()
        tools = {t.name: t for t in listed.tools}
        schema_dump = [_dump_tool(t) for t in listed.tools]
        with open(
            os.path.join(OUTPUT_DIR, "schema_dump.json"), "w", encoding="utf-8"
        ) as f:
            json.dump(schema_dump, f, ensure_ascii=False, indent=2)

        async def run_tool(exec_case):
            t_name = exec_case.get("tool")
            expect_error = bool(exec_case.get("expect_error", False))
            expected = exec_case.get("expected_output")
            not_empty = bool(exec_case.get("not_empty", False))
            error_contains = exec_case.get("error_contains")
            arguments = exec_case.get("arguments", {})

            if t_name not in tools:
                return {
                    "tool": t_name,
                    "verdict": "fail",
                    "status": "error",
                    "error": "Not found",
                    "reason": "工具未注册",
                }

            try:
                result = await client.call_tool(t_name, arguments)
            except Exception as e:
                err = str(e)
                ok = expect_error and (
                    (error_contains is None) or (error_contains in err)
                )
                return {
                    "tool": t_name,
                    "verdict": "pass" if ok else "fail",
                    "status": "exception",
                    "error": err,
                    "reason": (
                        "期望报错且异常信息匹配"
                        if ok
                        else "协议层异常，且与 expect_error 断言不符"
                    ),
                }

            text = _text_of(result)
            payload = _payload_of(result)
            is_error = bool(getattr(result, "is_error", False))

            if expect_error:
                ok = is_error and ((error_contains is None) or (error_contains in text))
                return {
                    "tool": t_name,
                    "verdict": "pass" if ok else "fail",
                    "status": "error" if is_error else "success",
                    "error": text[:500] if is_error else "",
                    "reason": (
                        "期望报错且错误信息匹配"
                        if ok
                        else (
                            "期望报错但工具正常返回"
                            if not is_error
                            else f"错误信息未包含关键字: {error_contains}"
                        )
                    ),
                }

            if is_error:
                return {
                    "tool": t_name,
                    "verdict": "fail",
                    "status": "error",
                    "error": text[:500],
                    "reason": "不应报错却返回 is_error",
                }

            ok = True
            reason = ""
            if expected is not None:
                ok = _contains(payload, expected)
                reason = "" if ok else f"返回值不包含期望内容: {expected}"
            elif not_empty:
                ok = not _is_empty(payload)
                reason = "" if ok else "期望返回非空，但工具返回了空内容"
            return {
                "tool": t_name,
                "verdict": "pass" if ok else "fail",
                "status": "success",
                "result": (text or json.dumps(payload, ensure_ascii=False))[:500],
                "reason": reason,
            }

        results = [await run_tool(c) for c in executions]
        with open(
            os.path.join(OUTPUT_DIR, "execution_results.json"),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
    print("[Info] Execution finished")


if __name__ == "__main__":
    anyio.run(main)
