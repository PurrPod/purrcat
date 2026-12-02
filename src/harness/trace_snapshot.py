"""把 agent 节点的 memory.jsonl 渲染为可读的 trace.md。

供评测器在任务结束后归档执行工人的轨迹快照。
"""

import json
import os


def format_memory_trace(memory_path: str) -> str:
    trace_lines = ["# Trace(U:user;A:assistant;C:calltool;R:result's snip)"]
    if os.path.exists(memory_path):
        try:
            with open(memory_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    msg = json.loads(line)
                    role = msg.get("role")
                    if role == "user":
                        content = msg.get("content", "")
                        trace_lines.append(f'\n[U]"{content}"')
                    elif role == "assistant":
                        content = msg.get("content", "")
                        reasoning = msg.get("reasoning_content", "")
                        a_text = ""
                        if reasoning:
                            a_text += f"{reasoning}\n"
                        if content:
                            a_text += f"{content}"
                        if a_text.strip():
                            trace_lines.append(f"\n[A]{a_text.strip()}")
                        for tc in msg.get("tool_calls", []):
                            func_name = tc.get("function", {}).get(
                                "name", "unknown_tool"
                            )
                            trace_lines.append(f"\n[C]{func_name}")
                    elif role == "tool":
                        raw_content = msg.get("content", "")
                        snip = ""
                        try:
                            parsed = json.loads(raw_content)
                            if isinstance(parsed, dict):
                                if (
                                    "metadata" in parsed
                                    and "snip" in parsed["metadata"]
                                ):
                                    snip = parsed["metadata"]["snip"]
                                elif "summary" in parsed:
                                    snip = str(parsed["summary"])
                                else:
                                    snip = raw_content[:100] + "..."
                            else:
                                snip = raw_content[:100] + "..."
                        except json.JSONDecodeError:
                            snip = raw_content[:100] + "..."
                        snip = snip if snip else "执行成功 (无简述)"
                        trace_lines.append(f"\n[R]{snip}")
        except Exception as e:
            trace_lines.append(f"\n[Error] 解析轨迹失败: {str(e)}")
    else:
        trace_lines.append("\n[Error] 未找到测试工人的记忆文件")
    return "\n".join(trace_lines)


def write_memory_trace(memory_path: str, output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as out_f:
        out_f.write(format_memory_trace(memory_path))
