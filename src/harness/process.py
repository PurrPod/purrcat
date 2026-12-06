import asyncio
import datetime
import json
import os
import re
import threading
import time
import uuid
from typing import Any, List

from src.model.facade import Model
from src.utils._fs import read_jsonl
from src.utils.config import DATA_DIR, get_agent_model, get_model_entry

from . import checkpoint as checkpoint_io
from . import (
    dag_state,
    graph_spec,
    node_io,
    node_runner,
    reset,
    task_persistence,
    task_scheduler,
    task_state,
)
from .enums import NodeState, TaskSource, TaskState
from .executor import DEFAULT_WORKER_NAME, ExecutorError, resolve_executor

TASK_INSTANCES = {}


def _resolve_task_core(core: Any) -> str:
    """任务使用的模型 id：图中/快照里的 id 有效则沿用，失效则回退默认模型。"""
    model_id = str(core or "").strip()
    if model_id and get_model_entry(model_id):
        return model_id
    fallback = get_agent_model()
    if model_id:
        print(f"[Warn][Task] 模型 {model_id!r} 不存在，回退到默认模型 {fallback!r}")
    return fallback


def safe_task_dir_name(name: str) -> str:
    """把任务名清洗成可做目录名的片段（Windows 不允许冒号、斜杠等字符）。"""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "")).strip().rstrip(".")
    return cleaned[:80] or "task"


def normalize_task_source(source) -> str:
    """把 TaskSource 枚举或字符串归一成纯字符串；空值回落到 system。"""
    value = getattr(source, "value", source)
    return str(value or TaskSource.SYSTEM.value)


def task_source_for_ui(plugin_id) -> str:
    """UI 插件派发的任务记录为 ui:<plugin_id>；未提供插件 id 时回落 user。"""
    pid = str(plugin_id or "").strip()
    if not pid:
        return TaskSource.USER.value
    return f"ui:{pid}"


def load_task_instance(task_id: str):
    """按需把任务从磁盘 checkpoint 加载回内存（幂等）。

    启动时不再全量扫盘实例化；只有在真正操作任务（注入、重置、审批、推送等）
    时才调用本函数。查看图谱/记录走磁盘读取，不触发实例化。找不到存档时返回 None。
    """
    task = TASK_INSTANCES.get(task_id)
    if task:
        return task

    from src.utils.task_store import find_task_dir

    task_dir = find_task_dir(task_id)
    if not task_dir:
        return None

    task = Task.load_checkpoint(task_dir)
    if task:
        print(f"[Debug][Harness] Loaded task from disk: {task.task_id}")
    return task


def set_task_state(task_id, state):
    instance = TASK_INSTANCES.get(task_id)
    if instance:
        instance.state = state


def kill_task(task_id):
    task = TASK_INSTANCES.get(task_id)
    if not task or not task_state.accepts_kill(task.state):
        return False
    task.kill()
    task.state = TaskState.KILLED
    # 立即落盘：即使引擎协程不在运行，磁盘也不能停留在 running
    task.save_state()
    return True


def inject_task_instruction(task_id: str, content: str, node_id: str) -> bool:
    """全局指令注入函数：强制要求指定节点，彻底废弃广播模式"""
    if not node_id:
        return False

    if task_id in TASK_INSTANCES:
        task = TASK_INSTANCES[task_id]

        # 拦截不存在的节点
        if node_id not in task.node_list:
            return False

        # 精确调用规范化 API 进行单节点注入
        result = task.inject_instruction(node_id, content)
        return result.get("status") == "success"

    return False


class Task:
    def __init__(
        self,
        task_name: str,
        inputs: dict,
        executor: str = None,
        worker_kind: str = None,
        task_id: str = None,
        source: str = TaskSource.SYSTEM.value,
        graph_snapshot: dict = None,
    ):
        self.task_id = task_id or uuid.uuid4().hex
        self.task_name = task_name
        self.inputs = inputs
        self.outputs = {}
        self.executor = executor or DEFAULT_WORKER_NAME
        self.worker_kind = worker_kind or None
        self.source = normalize_task_source(source)

        self.node_state = {}  # 节点状态 {node_id: NodeState}
        self.output_port_states = {}  # 端口状态 {source_node: {source_port: PortState}}
        self.node_memory = {}  # 控制指令寄存器 {node_id: {"force_push": []}}
        self.node_types = {}  # 节点类型映射 {node_id: node_type}（信封校验用）

        # 🌟 已彻底移除在内存中存储大体积的 edge_mailboxes

        self.node_list = {}
        self.graph = {}
        self.running_tasks = {}

        self.state = TaskState.READY
        self.create_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.checkpoint_dir = os.path.join(
            DATA_DIR,
            "checkpoints",
            "task",
            f"{safe_task_dir_name(self.task_name)}_{self.task_id}",
        )

        # 🌟 新增：统计性能监控指标
        self.total_tokens = 0
        self.execution_time = 0.0
        # 按节点累计的执行统计：{node_id: {"tokens", "execution_time", "runs"}}
        self.node_stats = {}
        self._start_time = None
        self.started_at = None  # 本次运行起点（epoch 秒）
        self.finished_at = None  # 最近一次终态时间（epoch 秒）

        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._killed = False
        self._loop = None
        self.init_error = None

        self.load_graph(graph_snapshot=graph_snapshot)
        self.core = _resolve_task_core(self.graph.get("core"))
        self.model = Model(self.core)

        self.reload()

        # 🌟 只在创建时保存一次元数据，后续不再修改
        self.save_meta()

        # 初始化成功后才注册：构造中途异常不能留下节点状态未恢复的半成品实例，
        # 否则下一次注入会基于全 READY 的假状态把已完成节点重新跑一遍。
        if self.task_id not in TASK_INSTANCES:
            TASK_INSTANCES[self.task_id] = self

    def load_graph(self, graph_snapshot: dict = None):
        """解析 executor；传入快照时直接复用（worker 不依赖 GRAPHS_DIR）。"""
        if graph_snapshot is not None:
            self.graph = graph_snapshot
            self.worker_kind = self.worker_kind or "worker-team"
        else:
            try:
                resolved = resolve_executor(self.executor, self.worker_kind)
            except ExecutorError as e:
                message = str(e)
                self.state = TaskState.ERROR
                self.init_error = message
                return {"status": "error", "message": message}
            self.executor = resolved["name"]
            self.worker_kind = resolved["kind"]
            self.graph = resolved["graph"]

        error_msg = graph_spec.validate_global_inputs(
            self.inputs, self.graph.get("global_schema", {})
        )
        if error_msg:
            self.state = TaskState.ERROR
            self.init_error = error_msg
            return {"status": "error", "message": error_msg}

        err = self._build_node_instances()
        if err:
            self.state = TaskState.ERROR
            self.init_error = err
            return {"status": "error", "message": err}

        return {"status": "success", "message": "图表解析与参数校验通过"}

    def _build_node_instances(self) -> str:
        """按 self.graph 重建节点实例/类型/状态（覆盖 node_list）。返回错误信息，无则空串。

        从 checkpoint 恢复的任务可能因输入参数校验失败在 build 之前提前 return，
        导致 node_list 为空；reset/注入等操作据此兜底重建，避免误报"节点不存在"。
        """
        self.node_list = {}
        self.node_types = {}
        (
            self.node_list,
            self.node_types,
            built_states,
            err,
        ) = graph_spec.build_node_instances(self.graph)
        self.node_state.update(built_states)
        return err

    def _ensure_node_list(self) -> str:
        """reset/注入前置兜底：node_list 为空时按自带 graph 重建。返回错误信息，无则空串。"""
        if self.node_list:
            return ""
        return self._build_node_instances()

    def _rebuild_nodes_keep_state(self) -> str:
        """按当前 graph 重建节点实例，保留已恢复的节点状态（用于续跑）。"""
        saved = dict(self.node_state)
        err = self._build_node_instances()
        if err:
            return err
        self.node_state = {
            node_id: saved.get(node_id, NodeState.READY) for node_id in self.node_list
        }
        return ""

    async def run(self, max_concurrency: int = 5):
        if self.state == TaskState.ERROR and self.init_error:
            return {"status": "error", "message": self.init_error}

        self._loop = asyncio.get_running_loop()

        # 🌟 记录运行启动时间
        start_time = time.time()
        self.started_at = start_time
        self.finished_at = None

        # kill 可能发生在引擎启动前（注入后立刻停止）：直接落终态，不再调度
        if self._killed or self.state == TaskState.KILLED:
            return self._finalize_killed(start_time)

        self.state = TaskState.RUNNING
        self.running_tasks.clear()

        try:
            while True:
                if self._killed:
                    return self._finalize_killed(start_time)

                runnable_nodes = self._get_runnable_nodes()

                if not runnable_nodes and not self.running_tasks:
                    if task_state.any_suspended(self.node_state):
                        self.state = TaskState.INTERRUPTED
                        self._finish_run(start_time)
                        self.save_state()  # 🌟 状态极小，直接同步写
                        return {
                            "status": "suspended",
                            "message": task_state.suspended_message(
                                self.node_state, self.node_types
                            ),
                        }
                    self.state = TaskState.COMPLETED
                    self._finish_run(start_time)
                    self.save_state()  # 🌟 状态极小，直接同步写
                    return {"status": "success", "outputs": self.outputs}

                error = await task_scheduler.run_round(
                    self,
                    runnable_nodes,
                    max_concurrency=max_concurrency,
                    save_state=self.save_state,
                )
                if error:
                    self._finish_run(start_time)
                    await asyncio.to_thread(self.save_state)
                    return error

        except Exception as e:
            self.state = TaskState.ERROR
            self._finish_run(start_time)
            await asyncio.to_thread(self.save_state)
            return {"status": "error", "message": f"引擎异常: {str(e)}"}

    def _finish_run(self, start_time: float) -> None:
        """累加本次运行耗时，并记录终态时间供耗时接口使用。"""
        now = time.time()
        self.execution_time += now - start_time
        self.finished_at = now

    async def _execute_node_wrapper(self, node_id: str, node_instance: Any):
        """核心包装器：隔离重型 I/O，让主循环轻装上阵"""
        started = time.time()
        try:
            return await node_runner.execute_node(
                node_id,
                node_instance,
                context=self,
                build_inputs=self._build_node_inputs,
                save_outputs=self._save_node_outputs,
            )
        finally:
            self.record_node_time(node_id, time.time() - started)

    def _node_stat_entry(self, node_id: str) -> dict:
        """取（或创建）单节点统计条目；调用方需持有 `_lock`。"""
        stats_map = getattr(self, "node_stats", None)
        if stats_map is None:
            stats_map = {}
            self.node_stats = stats_map
        return stats_map.setdefault(
            node_id, {"tokens": 0, "execution_time": 0.0, "runs": 0}
        )

    def add_node_tokens(self, node_id: str, tokens: int) -> None:
        """累加任务总 token 与指定节点的 token。"""
        with self._lock:
            self.total_tokens += tokens
            self._node_stat_entry(node_id)["tokens"] += tokens

    def record_node_time(self, node_id: str, seconds: float) -> None:
        """累加指定节点的执行耗时与运行次数。"""
        with self._lock:
            entry = self._node_stat_entry(node_id)
            entry["execution_time"] += seconds
            entry["runs"] += 1

    def get_node_stats(self, node_id: str) -> dict:
        """返回指定节点的统计快照；未知节点返回空字典。"""
        with self._lock:
            stats = (getattr(self, "node_stats", {}) or {}).get(node_id)
            return dict(stats) if stats else {}

    def _handle_node_success(self, node_id: str, result: dict):
        """节点成功：置 COMPLETED 并点亮下游端口（顺序固定）。"""
        dag_state.mark_success(
            self.node_state,
            self.output_port_states,
            node_id,
            result,
            self.graph.get("edges", []),
        )

    def _get_port_declared_type(self, node_id: str, direction: str, port_name: str):
        """读节点 schema 中端口的类型声明（支持 union 列表）；动态端口返回 None（视为 any）"""
        node_type = self.node_types.get(node_id)
        if not node_type:
            return None
        from src.harness.node import get_node_schema

        schema = get_node_schema(node_type)
        if not schema:
            return None
        for port_def in schema.get(direction, []):
            if port_def.get("name") == port_name:
                if port_def.get("port_type") == "dynamic":
                    return None
                return port_def.get("type", "any")
        return None  # 端口不在 schema 里（动态变量名）→ any

    def _build_node_inputs(self, node_id: str) -> dict:
        """纯文件指针推导，从上游物理文件组装 input（信封化 + 类型硬校验）"""
        return node_io.build_node_inputs(
            checkpoint_dir=self.checkpoint_dir,
            graph=self.graph,
            output_port_states=self.output_port_states,
            node_id=node_id,
            declared_type=self._get_port_declared_type,
            log=self.log,
        )

    # 大内容剥离阈值：声明为 file 的端口，data 超过此长度自动落盘
    FILE_STRIP_THRESHOLD = node_io.FILE_STRIP_THRESHOLD

    def _save_node_outputs(self, node_id: str, result: dict):
        """节点输出按端口 schema 包装为信封落盘；file 端口大内容自动剥离为文件"""
        node_io.save_node_outputs(
            checkpoint_dir=self.checkpoint_dir,
            node_id=node_id,
            result=result,
            declared_type=lambda port: self._get_port_declared_type(
                node_id, "outputs", port
            ),
            log=self.log,
            strip_threshold=self.FILE_STRIP_THRESHOLD,
        )

    def _get_runnable_nodes(self) -> List[str]:
        return task_scheduler.get_runnable_nodes(self)

    def _update_port_states(self, source_node_id: str, outputs: dict):
        """只更新状态红绿灯，坚决不碰载荷数据"""
        dag_state.update_port_states(
            self.output_port_states,
            source_node_id,
            outputs,
            self.graph.get("edges", []),
        )

    def _cascade_skip(self, node_id: str):
        dag_state.cascade_skip(
            self.node_state,
            self.output_port_states,
            node_id,
            self.graph.get("edges", []),
        )

    def inject_instruction(
        self, node_id: str, instruction: str, source: str = "user"
    ) -> dict:
        """
        🌟 官方推荐的指令注入入口：自带类型校验和正确的级联重置（新架构）
        通过 node_memory 传递指令。
        source: "user"（前端/REST 人类通道）或 "agent"（主 Agent 工具通道）。
        人工干预节点只接受人类指令，Agent 无权注入。
        """
        err = self._ensure_node_list()
        if err:
            return {"status": "error", "message": err}
        if node_id not in self.node_list:
            return {"status": "error", "message": "节点不存在"}

        # 1. 严格的类型校验！拦截非 Agent 节点
        from src.harness.node.agent_node import AgentNode

        if not isinstance(self.node_list[node_id], AgentNode):
            return {
                "status": "error",
                "message": "拒绝操作：只有 Agent 类型的节点才能注入指令和记忆！",
            }

        # 2. 权限拦截：人工干预节点是人类专属通道，Agent 无权强制注入
        if source == "agent" and self.node_types.get(node_id) == "human_intervention":
            return {
                "status": "error",
                "message": (
                    "拒绝操作：[人工干预] 节点只接受人类亲自输入的指令，"
                    "Agent 没有对人工干预节点注入指令的权力。"
                    "请把问题转达给用户，由用户在任务面板输入指令后工作流才会继续。"
                ),
            }

        # 3. 🌟 新架构：将指令放入 node_memory 的 force_push 队列
        #    注入＝「续跑」而非「重跑」：本节点记忆里已含上游上下文，
        #    重跑时不能再吸收一次上游 messages，否则上游整段会重复落盘
        task_state.queue_force_push(self.node_memory, node_id, instruction)

        # 4. 用户重新注入即新的运行意图，必须清掉上一次的停机标记
        self._killed = False

        # 5. 触发正确的级联重置 (is_injection=True，保护当前节点的记忆)
        self._cascade_reset(node_id, is_injection=True)

        # 6. 唤醒整个任务流：运行中保持 RUNNING，避免 API 误判后重复拉起引擎
        self.state = task_state.wake_state(self.state)

        # 🌟 状态极小，直接同步写
        self.save_state()

        return {"status": "success", "message": "指令已注入，下游链路状态已重置！"}

    def reset_node(self, node_id: str) -> dict:
        """用户点击'重新运行'的入口：目标节点连带下游一起彻底清空记忆"""
        err = self._ensure_node_list()
        if err:
            return {"status": "error", "message": err}
        if node_id not in self.node_list:
            return {"status": "error", "message": "节点不存在"}

        # 🌟 修复：记录重置前的任务状态
        was_running = self.state == TaskState.RUNNING

        # 用户显式重置即新的运行意图，清掉停机标记，否则引擎拉起后会立即退出
        self._killed = False

        # 触发彻底的级联重置 (is_injection=False，连目标节点的记忆一起扬了)
        self._cascade_reset(node_id, is_injection=False)

        # 🌟 修复：如果本来就在后台大循环里跑着，就不要把大任务的状态改成 READY，防止外层重复拉起死循环
        if not was_running:
            self.state = TaskState.READY

        # 🌟 状态极小，直接同步写
        self.save_state()

        return {"status": "success", "message": "节点及其下游已彻底重置！"}

    def _cascade_reset(self, start_node_id: str, is_injection: bool):
        """
        🌟 核心数据流清理逻辑（新架构）：
        is_injection=True 代表是指令注入，目标节点的记忆必须保留！
        is_injection=False 代表彻底重跑，目标节点的记忆也要清空！

        记忆不再由 Task 管理，而是由各 AgentNode 自行管理在 nodes/ 目录下。
        """

        def _cancel(task):
            # 核心修复：使用线程安全的委托调用
            if self._loop and self._loop.is_running():
                self._loop.call_soon_threadsafe(task.cancel)
            else:
                task.cancel()

        with self._lock:
            reset.cascade_reset(
                start_node_id=start_node_id,
                is_injection=is_injection,
                checkpoint_dir=self.checkpoint_dir,
                node_state=self.node_state,
                output_port_states=self.output_port_states,
                running_tasks=self.running_tasks,
                edges=self.graph.get("edges", []),
                cancel_task=_cancel,
            )

    def save_meta(self):
        """保存任务创建时不变的静态数据。"""
        task_persistence.save_meta(self)

    def save_state(self):
        """高频写状态红绿灯；`_io_lock` 串行化，防止并发写坏 state.json。"""
        task_persistence.save_state(self)

    def _save_state_unlocked(self):
        task_persistence.save_state_unlocked(self)

    def save(self):
        """兼容旧接口，已废弃，使用 save_meta() 和 save_state() 替代"""
        self.save_state()

    def reload(self):
        """兼容新旧版本读档；细节见 task_persistence.reload。"""
        task_persistence.reload(self)

    def migrate_old_memory(self, old_memory: dict):
        """将旧格式的 node_memory 迁移到新的节点自治目录结构"""
        task_persistence.migrate_old_memory(self, old_memory)

    def kill(self):
        if not task_state.accepts_kill(self.state):
            return
        self._killed = True
        # 🌟 修复：立即打断所有正在运行的协程，而不是傻等它们跑完当前步骤
        self._cancel_all_tasks()
        # 运行中的节点不能以 RUNNING 落盘，统一标记为 killed
        task_state.mark_killed_nodes(self.node_state)

    def _finalize_killed(self, start_time: float) -> dict:
        """统一落停机终态：取消协程、运行中节点标记 killed、写盘。"""
        self._cancel_all_tasks()
        task_state.mark_killed_nodes(self.node_state)
        self.state = TaskState.KILLED
        self._finish_run(start_time)
        self.save_state()
        return {"status": "killed", "message": "⛔ 进程已被人工/系统强行中止"}

    def _cancel_all_tasks(self):
        for task in list(self.running_tasks.keys()):
            if not task.done():
                # 核心修复：使用线程安全的委托调用
                if self._loop and self._loop.is_running():
                    self._loop.call_soon_threadsafe(task.cancel)
                else:
                    task.cancel()

    @staticmethod
    def load_checkpoint(checkpoint_dir: str) -> "Task":
        # 🌟 修复：任务复活需要的基础设定（如名字、节点结构）都在 meta.json 里
        data = checkpoint_io.read_task_descriptor(checkpoint_dir)
        if data is None:
            return None

        task_id = data.get("task_id")
        task_name = data.get("name", data.get("task_name", "unnamed_task"))
        executor = data.get("executor") or data.get("graph_name") or DEFAULT_WORKER_NAME
        worker_kind = data.get("worker_kind") or "worker-team"
        inputs = data.get("inputs", {})
        saved_core = data.get("core", "")
        graph_snapshot = data.get("graph") or None

        task = Task(
            task_name=task_name,
            inputs=inputs,
            executor=executor,
            worker_kind=worker_kind,
            task_id=task_id,
            graph_snapshot=graph_snapshot,
        )
        task.checkpoint_dir = checkpoint_dir

        task.create_time = data.get(
            "create_time", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )

        if saved_core:
            resolved_core = _resolve_task_core(saved_core)
            if resolved_core != task.core:
                task.core = resolved_core
                from src.model.facade import Model as FacadeModel

                task.model = FacadeModel(task.core)

        return task

    def get_logs(self):
        log_path = os.path.join(self.checkpoint_dir, "log.jsonl")
        if not os.path.exists(log_path):
            return []
        return read_jsonl(log_path)

    def get_injectable_nodes_info(self) -> list:
        """返回支持注入的节点信息 (结构化 List)，供前端渲染或 Agent 工具格式化"""
        nodes_info = []

        # 1. 建立 node_id 到 node_name 的映射 (从画布原始 graph 中提取)
        node_names = {}
        for node_data in self.graph.get("nodes", []):
            node_names[node_data["id"]] = node_data.get("name", node_data["id"])

        # 2. 遍历内存中的实例列表，筛选具备注入能力的节点
        # （人工干预节点只接受人类在前端面板输入指令，对 Agent 的注入视图隐藏）
        for node_id, node_instance in self.node_list.items():
            if getattr(node_instance, "can_inject", False):
                if self.node_types.get(node_id) == "human_intervention":
                    continue
                node_name = node_names.get(node_id, node_id)
                state = self.node_state.get(node_id, NodeState.READY)
                state_str = state.value if hasattr(state, "value") else str(state)

                # 返回标准的 dict 结构
                nodes_info.append(
                    {"id": node_id, "name": node_name, "state": state_str}
                )

        return nodes_info

    def log(self, log_type: str, content: str, node_id: str):
        """兼容 BaseNode.log 的接口，参数顺序: (log_type, content, node_id)"""
        log_entry = {
            "timestamp": int(time.time() * 1000),
            "node_id": node_id,
            "type": log_type,
            "content": content,
        }

        os.makedirs(self.checkpoint_dir, exist_ok=True)
        log_path = os.path.join(self.checkpoint_dir, "log.jsonl")

        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
