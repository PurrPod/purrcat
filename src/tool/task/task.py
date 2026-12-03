"""Task 工具主入口 - 统一调度任务创建、终止、查询和注入操作"""

import os
import traceback

from src.tool.task import _shared
from src.tool.task.task_operations import (
    add_task_operation,
    kill_task_operation,
    list_tasks_operation,
    submit_request_operation,
    get_task_details_operation,
)
from src.tool.task.vision import vision, vision_inline
from src.tool.filesystem.exceptions import FileSystemError, HostPathNotFoundError
from src.tool.utils.format import error_response, text_response, warning_response


def _worker_label(kind: str) -> str:
    """列表展示标签由 kind 派生，不维护独立字段。"""
    return "[worker]" if kind == "worker" else "[worker-team]"


def _get_workers_help_text(workers: list) -> str:
    """格式化可用 Worker（executor）列表，提供保姆级指南"""
    if not workers:
        return "当前没有任何可用的 Worker（graph 或 enable: worker 的 agentloop）。"

    lines = ["当前所有可用的 Worker（executor）及其所需 inputs 如下："]
    for info in workers:
        schema = info.get("schema", {})
        lines.append(
            f"\n- {_worker_label(info['kind'])} {info['name']}: "
            f"{info.get('description') or '无描述'} "
            f"(驱动核心: {info.get('model') or 'task 默认模型'})"
        )
        if schema:
            lines.append("   需要的 inputs 参数:")
            for k, v in schema.items():
                is_req = v.get("required", True)
                req_mark = "必填" if is_req else "可选"
                param_type = v.get("type", "any")
                desc = v.get("description", "无描述")
                lines.append(f"     - {k} ({param_type}, {req_mark}): {desc}")
        else:
            lines.append("   需要的 inputs 参数: 无")
    return "\n".join(lines)


def Task(action: str, **kwargs) -> str:
    try:
        action = action.strip().lower() if action else ""
        if action not in [
            "list_workers",
            "list_tasks",
            "add",
            "kill",
            "submit_request",
            "get_details",
            "vision",
        ]:
            return error_response(f"无效的操作: {action}", "无效action")

        if action == "list_workers":
            from src.harness.executor import list_workers

            return text_response(
                _get_workers_help_text(list_workers()), "可用 Worker 列表"
            )
        if action == "list_tasks":
            return _handle_list_tasks()
        if action == "add":
            return _handle_add(**kwargs)
        if action == "kill":
            return _handle_kill(**kwargs)
        if action == "submit_request":
            return _handle_submit_request(**kwargs)
        if action == "get_details":
            return _handle_get_details(**kwargs)
        if action == "vision":
            return _handle_vision(**kwargs)
    except Exception as e:
        traceback.print_exc()
        return error_response(f"任务异常: {str(e)}", "Task执行异常")


def _handle_add(**kwargs) -> str:
    from src.harness.executor import (
        DEFAULT_WORKER_NAME,
        ExecutorError,
        resolve_executor,
    )

    name = kwargs.get("name")
    executor = kwargs.get("executor") or DEFAULT_WORKER_NAME
    worker_kind = kwargs.get("worker_kind") or None
    inputs = kwargs.get("inputs") or {}

    if not name:
        return error_response(
            "缺少必需参数: name。请为任务起一个简短的名称。", "缺少name"
        )

    # 新增：清洗并校验任务名称，防止路径非法字符和目录穿越
    name = str(name).strip()
    name_error = _shared.validate_task_name(name)
    if name_error:
        return error_response(name_error, "名称非法")

    try:
        resolved = resolve_executor(executor, worker_kind)
    except ExecutorError as e:
        return error_response(
            f"{e}\n引导建议：请先调用 action='list_workers' 获取正确的 executor "
            "与 worker_kind，请勿随意编造名称！",
            "Worker不存在",
        )

    param_schema = resolved["schema"]

    missing_required = _shared.collect_missing_required(param_schema, inputs)
    extra_keys = _shared.collect_extra_keys(param_schema, inputs)
    param_error = _shared.build_param_error_text(
        missing_required, extra_keys, resolved["name"]
    )
    if param_error:
        return error_response(param_error, "参数错误")

    try:
        result, error = add_task_operation(
            name, inputs, resolved["name"], resolved["kind"]
        )
        if error:
            return warning_response(error, "任务创建失败")
        return text_response(
            f"任务ID: {result['task_id']}\n信息: {result['message']}",
            "任务已创建",
        )
    except Exception as e:
        return error_response(f"任务创建异常: {e}", "创建任务异常")


def _handle_list_tasks() -> str:
    result, error = list_tasks_operation()
    if error:
        return warning_response(error, "获取失败")
    # {"tasks": result["tasks"]} 转为平文本
    tasks_str = "\n".join(
        [
            f"ID: {t['task_id']} | 名称: {t['name']} | "
            f"Worker: {_worker_label(t['worker_kind'])} {t['executor']} | "
            f"状态: {t['state']}"
            for t in result["tasks"]
        ]
    )
    return text_response(tasks_str or "当前无任务。", f"发现 {result['count']} 个任务")


def _handle_kill(**kwargs) -> str:
    task_id = kwargs.get("task_id")
    if not task_id:
        return error_response("缺少必需参数: task_id", "缺少task_id")
    result, error = kill_task_operation(task_id)
    return (
        warning_response(error, "终止失败")
        if error
        else text_response(result["message"], "任务已终止")
    )


def _handle_submit_request(**kwargs) -> str:
    task_id = kwargs.get("task_id")
    content = kwargs.get("content")
    node_id = kwargs.get("node_id")

    if not task_id:
        return error_response("缺少必需参数: task_id", "缺少task_id")
    if not content:
        return error_response("缺少必需参数: content", "缺少content")
    if not node_id:
        return error_response(
            "缺少必需参数: node_id。必须精确指定要向哪个节点注入指令，不支持广播！",
            "缺少node_id",
        )

    result, error = submit_request_operation(task_id, content, node_id)

    if error:
        return warning_response(error, "注入失败")
    return text_response(result["message"], "指令已成功注入")


def _handle_get_details(**kwargs) -> str:
    task_id = kwargs.get("task_id")
    if not task_id:
        return error_response("缺少必需参数: task_id", "缺少task_id")

    result, error = get_task_details_operation(task_id)
    if error:
        return warning_response(error, "获取详情失败")

    # ===== 在此层进行 LLM 友好的平文本渲染 =====
    nodes_info = result.get("nodes", [])
    if not nodes_info:
        dashboard_text = "当前任务没有任何可交互的挂起节点。"
    else:
        lines = [
            "以下是当前等待/正在运行的交互节点，你可以使用 submit_request 注入指令）："
        ]
        for node in nodes_info:
            lines.append(
                f"- 节点: [{node['name']}] (ID: {node['id']}) | 状态: {node.get('state', '未知')}"
            )
        dashboard_text = "\n".join(lines)

    return text_response(dashboard_text, "任务详情")


def _handle_vision(**kwargs) -> str:
    """视觉能力：调用方模型开 vision 直注时直接返回图片本体；否则走视觉顾问分析"""
    attachment_paths = kwargs.get("attachment_paths") or []
    if not attachment_paths:
        return error_response(
            "vision 操作必须提供 attachment_paths 参数（附件路径数组，支持图片/视频/音频）",
            "参数缺失",
        )

    # vision 直注模式：调用方模型自身支持视觉（model.json vision=true），
    # 直接把图片塞回对话（相当于读取图片），无需 prompt 描述、不调视觉顾问
    if kwargs.pop("_vision_mode", False):
        session_id = kwargs.get("_session_id")
        used_bytes = int(kwargs.get("_request_bytes") or 0)
        limit_bytes = int(kwargs.get("_request_limit_bytes") or 0)
        # 直注新增体积约等于图片文件大小的 1.4 倍（base64 膨胀）
        extra_bytes = 0
        for path in attachment_paths:
            try:
                extra_bytes += int(os.path.getsize(path) * 1.4)
            except OSError:
                pass
        if session_id and limit_bytes > 0 and used_bytes + extra_bytes > limit_bytes:
            print(
                f"[Debug][Vision] Direct request size ~{(used_bytes + extra_bytes) / 1024 / 1024:.1f}MB "
                f"exceeds limit {limit_bytes / 1024 / 1024:.1f}MB, using vision advisor"
            )
            try:
                result = vision(
                    paths=attachment_paths,
                    prompt=kwargs.get("prompt")
                    or "请用中文简洁描述这些附件的主要内容（200 字以内），不要推测。",
                )
                content = result.get("analysis_result") or str(result)
                return text_response(
                    content,
                    f"请求体积超限，已由视觉顾问分析 {len(attachment_paths)} 个附件",
                )
            except Exception as e:
                return error_response(f"图片读取失败: {e}", "读取失败")

        try:
            return vision_inline(attachment_paths, session_id=session_id)
        except FileNotFoundError as e:
            # require_read 只查权限不查存在性，open() 会抛内建 FileNotFoundError
            return error_response(
                f"附件路径不存在: {e}，请先确认文件已生成（如截图需等待工具执行完成）",
                "路径不存在",
            )
        except HostPathNotFoundError as e:
            return error_response(str(e), "路径不存在")
        except FileSystemError as e:
            return error_response(str(e), "附件读取失败")

    try:
        result = vision(
            paths=attachment_paths,
            prompt=kwargs.get("prompt", "请详细描述这些附件。"),
        )
        # 直接把顾问的分析结论作为正文返回，让 agent 拿到纯净的顾问回答
        content = result.get("analysis_result") or str(result)
        return text_response(content, f"视觉顾问已分析 {len(attachment_paths)} 个附件")
    except HostPathNotFoundError as e:
        return error_response(str(e), "路径不存在")
    except FileSystemError as e:
        return error_response(str(e), "附件读取失败")
