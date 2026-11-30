import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import server  # noqa: F401
from app import mcp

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


async def main():
    schema_dump = [
        {"name": t.name, "description": t.description, "inputSchema": t.parameters}
        for t in mcp._tool_manager._tools.values()
    ]
    with open(os.path.join(OUTPUT_DIR, "schema_dump.json"), "w", encoding="utf-8") as f:
        json.dump(schema_dump, f, ensure_ascii=False, indent=2)

    try:
        with open("evals/evals.json", "r", encoding="utf-8") as f:
            evals = json.load(f)
    except Exception:
        print("❌ 找不到 evals.json")
        return

    executions = evals.get("executions", [])

    async def run_tool(exec_case):
        t_name = exec_case.get("tool")
        expect_error = bool(exec_case.get("expect_error", False))
        expected = exec_case.get("expected_output")
        not_empty = bool(exec_case.get("not_empty", False))
        error_contains = exec_case.get("error_contains")

        if t_name not in mcp._tool_manager._tools:
            return {
                "tool": t_name,
                "verdict": "fail",
                "status": "error",
                "error": "Not found",
                "reason": "工具未注册",
            }

        try:
            fn = mcp._tool_manager._tools[t_name].fn
            res = (
                await fn(**exec_case.get("arguments", {}))
                if asyncio.iscoroutinefunction(fn)
                else fn(**exec_case.get("arguments", {}))
            )
        except Exception as e:
            err = str(e)
            if expect_error:
                ok = (error_contains is None) or (error_contains in err)
                return {
                    "tool": t_name,
                    "verdict": "pass" if ok else "fail",
                    "status": "exception",
                    "error": err,
                    "reason": (
                        "期望报错且异常信息匹配"
                        if ok
                        else f"期望报错但异常信息未包含关键字: {error_contains}"
                    ),
                }
            return {
                "tool": t_name,
                "verdict": "fail",
                "status": "exception",
                "error": err,
                "reason": "不应报错却抛异常",
            }

        # 正常返回
        if expect_error:
            return {
                "tool": t_name,
                "verdict": "fail",
                "status": "success",
                "result": str(res)[:500],
                "reason": "期望报错但未抛出异常",
            }

        ok = True
        reason = ""
        if expected is not None:
            ok = str(expected) in str(res)
            reason = "" if ok else f"返回值不包含期望内容: {expected}"
        elif not_empty:
            ok = not _is_empty(res)
            reason = "" if ok else "期望返回非空，但工具返回了空内容"
        return {
            "tool": t_name,
            "verdict": "pass" if ok else "fail",
            "status": "success",
            "result": str(res)[:500],
            "reason": reason,
        }

    res = await asyncio.gather(*[run_tool(c) for c in executions])
    with open(
        os.path.join(OUTPUT_DIR, "execution_results.json"), "w", encoding="utf-8"
    ) as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("✅ 执行完毕")


if __name__ == "__main__":
    asyncio.run(main())
