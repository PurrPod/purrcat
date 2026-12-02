"""MCP 测试执行器：后台线程运行 l0/l1/l2 串行流水线并推送结果。"""

import threading
import traceback

from src.evolve.mcp.pipeline import run_mcp_pipeline, summarize_result


def run_mcp_eval_background(workplace_id: str, mcp_name: str, main_session_id: str):
    """启动后台线程跑 MCP 测试流水线。"""

    def _bg_task():
        try:
            result = run_mcp_pipeline(workplace_id, mcp_name)
            from src.agent.manager import manager

            icon = "🔔" if result.get("ok") else "⚠️"
            manager.agent_force_push(
                f"{icon} 【MCP 自动化测试完成】'{mcp_name}' 的 l0/l1/l2 流水线已结束。\n\n"
                f"{summarize_result(result)}",
                type="system",
            )
        except Exception as e:
            traceback.print_exc()
            from src.agent.manager import manager

            manager.agent_force_push(
                f"❌ MCP '{mcp_name}' 测试运行崩溃: {e}", type="system"
            )

    threading.Thread(
        target=_bg_task, daemon=True, name=f"MCPEval_{workplace_id}"
    ).start()
