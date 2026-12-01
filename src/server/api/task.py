import asyncio
import os
import traceback

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

# 用于激活运行中任务注入指令
from src.harness.process import (
    TASK_INSTANCES,
    Task,
    kill_task,
    load_task_instance,
    task_source_for_ui,
)
from src.harness.enums import TaskState
from src.server.api.task_views import (
    collect_frontend_memory,
    group_logs_by_node,
    locate_checkpoint_dir,
)
from src.utils.config import DATA_DIR
from src.harness.task_persistence import (
    approval_path,
    clear_node_approval,
    mark_node_approved,
    read_node_approvals,
)

# 引入统一封装的 API，支持访问休眠与活跃任务
from src.utils.task_api import (
    get_task_elapsed,
    get_task_list,
    get_task_state,
    get_task_token_usage,
    get_task_log_jsonl,
    delete_task,
)

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])

# 🌟 修复：持有后台引擎协程的强引用，防止 fire-and-forget 任务被 GC 中途回收
_BACKGROUND_ENGINE_TASKS = set()


def _load_task_from_checkpoint(task_id: str) -> Task:
    """按需把任务从磁盘 checkpoint 加载回内存；找不到则抛 404。

    程序重启后已结束/挂起任务不在 TASK_INSTANCES，reset/注入等操作先经此激活。
    """
    task = load_task_instance(task_id)
    if task:
        return task

    raise HTTPException(status_code=404, detail="Task not found or not active")


def _restart_task_engine(task):
    """安全重启任务引擎：兜住异常并写入任务日志，避免静默吞掉崩溃原因（前端只看到 ERROR 无提示）"""

    async def _runner():
        try:
            await task.run()
        except Exception as e:
            import traceback

            task.log(
                "ERROR",
                f"后台任务引擎异常: {e}\n{traceback.format_exc()}",
                "system",
            )

    t = asyncio.create_task(_runner())
    _BACKGROUND_ENGINE_TASKS.add(t)
    t.add_done_callback(_BACKGROUND_ENGINE_TASKS.discard)


class SubmitInstructionRequest(BaseModel):
    node_id: str = Field(description="目标 DAG 节点 id")
    content: str = Field(description="追加给该节点的指令内容")


class TaskPushReq(BaseModel):
    message: str = Field(description="推送给任务的补充消息")
    node_id: str = Field(default=None, description="目标节点 id；为空表示推给整个任务")


class RunTaskRequest(BaseModel):
    task_name: str = Field(description="任务显示名称")
    executor: str = Field(
        default="",
        description="执行器名：graph 名，或声明 enable: worker 的 agentloop 名；省略用 default_worker",
    )
    worker_kind: str = Field(
        default="", description="worker 类型：worker 或 worker-team"
    )
    inputs: dict = Field(
        default={},
        description="执行器入参；agentloop 只接受 prompt，graph 按其节点 schema",
    )
    plugin_id: str = Field(
        default="",
        description="派发方 UI 插件 id，任务来源记为 ui:<plugin_id>",
    )


@router.get("")
def list_tasks_api():
    """获取任务列表：正确使用重构后的 API，合并磁盘与内存"""
    try:
        return get_task_list()
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/run")
async def run_task_api(req: RunTaskRequest, background_tasks: BackgroundTasks):
    """创建并启动新任务：接收 executor（worker / worker-team）与初始输入参数，抛入后台异步执行"""
    try:
        task = Task(
            task_name=req.task_name,
            executor=req.executor or None,
            worker_kind=req.worker_kind or None,
            inputs=req.inputs,
            source=task_source_for_ui(req.plugin_id),
        )

        if task.state.value == "error" and task.init_error:
            raise HTTPException(status_code=400, detail=task.init_error)

        background_tasks.add_task(task.run)

        return {
            "status": "success",
            "task_id": task.task_id,
            "message": "Task started in background.",
        }
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{task_id}/state")
def get_task_state_endpoint(task_id: str):
    """获取极简的统一状态，并拼装出前端气泡需要的 memory (支持活跃与休眠任务)"""
    state_data = get_task_state(task_id)
    if not state_data:
        raise HTTPException(status_code=404, detail="Task not found")

    # 1. 定位物理文件夹 (内存中有就用内存的路径，没有就扫硬盘)
    checkpoint_dir = locate_checkpoint_dir(
        task_id, TASK_INSTANCES, os.path.join(DATA_DIR, "checkpoints", "task")
    )

    # 2. 合并内存强制指令与实时聊天记录，解决运行时前端空白的问题
    state_data["node_memory"] = collect_frontend_memory(
        task_id, TASK_INSTANCES, checkpoint_dir
    )
    # 人工审核节点的批准记录直接从检查点目录读取，刷新后仍然有效
    state_data["node_approvals"] = (
        read_node_approvals(checkpoint_dir) if checkpoint_dir else {}
    )
    # 禁用缓存：reset 后前端必须读到最新节点状态/记忆，避免命中旧 GET 缓存
    from fastapi.responses import JSONResponse

    return JSONResponse(content=state_data, headers={"Cache-Control": "no-store"})


@router.get("/{task_id}/token")
def get_task_token_usage_endpoint(task_id: str):
    """实时读取任务图累计 token 消耗（活跃任务读内存，休眠任务读 state.json）"""
    data = get_task_token_usage(task_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Task not found")

    from fastapi.responses import JSONResponse

    return JSONResponse(content=data, headers={"Cache-Control": "no-store"})


@router.get("/{task_id}/elapsed")
def get_task_elapsed_endpoint(task_id: str):
    """实时读取任务耗时（秒）：运行中按当前会话累加，结束后返回累计值。"""
    data = get_task_elapsed(task_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Task not found")

    from fastapi.responses import JSONResponse

    return JSONResponse(content=data, headers={"Cache-Control": "no-store"})


@router.post("/{task_id}/submit")
async def submit_instruction_api(task_id: str, req: SubmitInstructionRequest):
    """注入人工指令（任务必须在内存中处于活跃状态）"""
    task = _load_task_from_checkpoint(task_id)

    # 🌟 修复：先记录注入前的状态；任务仍在运行时交给现有引擎消费指令，绝不重复拉起第二个引擎
    was_running = task.state == TaskState.RUNNING

    # 使用新的规范化 API，自带类型校验和级联重置
    result = task.inject_instruction(req.node_id, req.content)

    if result["status"] == "error":
        raise HTTPException(status_code=400, detail=result["message"])

    if not was_running:
        _restart_task_engine(task)

    return result


@router.post("/{task_id}/push")
async def push_to_task(task_id: str, req: TaskPushReq):
    """精确注入：只向指定 Agent 节点注入（任务必须处于活跃状态）"""
    task = _load_task_from_checkpoint(task_id)

    if not req.node_id:
        raise HTTPException(
            status_code=400,
            detail="拒绝操作：必须指定 node_id，已废弃不安全的全局广播注入。",
        )

    # 🌟 修复：先记录注入前的状态；任务仍在运行时交给现有引擎消费指令，绝不重复拉起第二个引擎
    was_running = task.state == TaskState.RUNNING

    result = task.inject_instruction(req.node_id, req.message)
    if result["status"] == "error":
        raise HTTPException(status_code=400, detail=result["message"])

    if not was_running:
        _restart_task_engine(task)

    return {"status": "success", "message": "指令已精确注入"}


@router.get("/{task_id}/log")
def get_task_log_endpoint(task_id: str):
    """统一日志读取（直接读纯文本盘，绝不瞎唤醒休眠引擎）"""
    logs = get_task_log_jsonl(task_id)
    if logs is None:
        return {"task_id": task_id, "grouped_logs": {}}

    grouped_logs = group_logs_by_node(logs)
    return {"task_id": task_id, "grouped_logs": grouped_logs}


@router.get("/{task_id}/artifact")
def get_task_artifact(task_id: str, uri: str, mime: str = None):
    """按 purrcat:// URI（或绝对路径兜底）返回任务产物文件，供前端 preview 渲染"""
    import os

    from fastapi.responses import FileResponse

    from src.harness import envelope

    # 定位 checkpoint_dir：内存优先，磁盘兜底（与 state 端点同模式）
    checkpoint_dir = locate_checkpoint_dir(
        task_id, TASK_INSTANCES, os.path.join(DATA_DIR, "checkpoints", "task")
    )

    # parse_uri 内置路径穿越与 scheme 校验：非法一律返回 None
    path = envelope.parse_uri(uri, checkpoint_dir=checkpoint_dir)
    if path is None or not path.is_file():
        raise HTTPException(
            status_code=404, detail="Artifact not found or URI rejected"
        )

    # html 类产物强制沙箱，防止产物内脚本接触宿主页面上下文
    headers = {
        "Content-Security-Policy": "sandbox allow-scripts",
        # 禁用缓存：reset 清掉的产物，前端 <img>/<iframe> 不得命中旧缓存
        "Cache-Control": "no-store",
    }
    return FileResponse(str(path), media_type=mime, headers=headers)


@router.delete("/{task_id}")
def delete_task_endpoint(task_id: str):
    """删除任务：使用安全的物理删除 API，同时支持清理休眠和活跃任务"""
    if delete_task(task_id):
        return {"status": "ok", "message": "Task destroyed."}
    raise HTTPException(status_code=404, detail="Task not found or delete failed")


@router.post("/{task_id}/nodes/{node_id}/approve")
async def approve_node_api(task_id: str, node_id: str):
    """批准人工审核节点：注入放行指令，并把批准记录落盘供刷新后回显。"""
    task = _load_task_from_checkpoint(task_id)

    node_type = next(
        (
            node.get("type")
            for node in (task.graph or {}).get("nodes", [])
            if node.get("id") == node_id
        ),
        None,
    )
    if node_type != "human_intervention":
        raise HTTPException(
            status_code=400, detail="Only human review nodes can be approved"
        )

    node_state = getattr(
        task.node_state.get(node_id), "value", task.node_state.get(node_id)
    )
    if node_state != "waiting":
        raise HTTPException(status_code=400, detail="Node is not waiting for approval")

    if os.path.exists(approval_path(task.checkpoint_dir, node_id)):
        return {"status": "success", "approved": True, "already_approved": True}

    was_running = task.state == TaskState.RUNNING
    result = task.inject_instruction(node_id, "批准运行")
    if result["status"] == "error":
        raise HTTPException(status_code=400, detail=result["message"])

    # 先写盘再返回，避免刷新后圆环回退成黄色
    mark_node_approved(task.checkpoint_dir, node_id)

    if not was_running:
        _restart_task_engine(task)

    return {"status": "success", "approved": True}


@router.post("/{task_id}/nodes/{node_id}/reset")
async def reset_node_api(task_id: str, node_id: str):
    """供前端点击重置节点后调用，触发级联清理及引擎重启。

    任务可能已结束/程序重启后不在内存，先按需从 checkpoint 激活。
    """
    task = _load_task_from_checkpoint(task_id)

    result = task.reset_node(node_id)
    if result["status"] == "error":
        raise HTTPException(status_code=400, detail=result["message"])

    # 被重置回 READY 的节点不应再显示批准状态
    for approved_node_id in list(read_node_approvals(task.checkpoint_dir)):
        state = getattr(
            task.node_state.get(approved_node_id),
            "value",
            task.node_state.get(approved_node_id),
        )
        if state == "ready":
            clear_node_approval(task.checkpoint_dir, approved_node_id)

    # reset_node 内部已保护运行中状态；这里仅在引擎确实停了时重启，并兜住异常写入日志
    if task.state != TaskState.RUNNING:
        _restart_task_engine(task)

    return result


@router.post("/{task_id}/stop")
def stop_task_api(task_id: str):
    """优雅终止运行中的任务：与 DELETE 不同，这里只杀死进程但保留 checkpoint 供后续查看"""
    if kill_task(task_id):
        return {"status": "success", "message": "Task killed gracefully."}
    raise HTTPException(status_code=404, detail="Task not active or not found.")
