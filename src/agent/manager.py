import os
import hashlib
import threading
import time

from src.agent.agent import Agent
from src.agent.session_layout import compose_display_history
from src.agent.session_store import SessionStore


def _history_sig(history) -> tuple:
    """轻量历史签名：只比对长度与最后一条消息，用于跳过无变化的落盘。"""
    if not history:
        return (0, "")
    last = history[-1] or {}
    payload = "\x1f".join(
        [
            str(last.get("role") or ""),
            str(last.get("tool_call_id") or ""),
            str(len(last.get("tool_calls") or [])),
            str(last.get("content") or ""),
        ]
    )
    return (len(history), hashlib.sha1(payload.encode("utf-8", "ignore")).hexdigest())


class AgentManager:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(AgentManager, cls).__new__(cls)
                cls._instance._agent = None
                cls._instance._sensor_thread = None
                cls._instance._last_saved_sig = None
        return cls._instance

    # ==========================================
    # 1. 生命周期管理 (Lifecycle)
    # ==========================================
    def init_agent(self, name=None, session_id=None):
        if self._agent is not None:
            return self._agent.session_id

        print("[Info][Agent] Initializing global agent...")
        all_sessions = SessionStore.get_all_sessions()

        if not session_id:
            session_id = (
                max(
                    all_sessions.keys(),
                    key=lambda k: str(all_sessions[k].get("updated_at") or ""),
                )
                if all_sessions
                else SessionStore._generate_id()
            )

        history = SessionStore.load_session_history(session_id)
        if (
            history
            and history[-1].get("role") == "assistant"
            and history[-1].get("tool_calls")
        ):
            history.pop()

        # 恢复该会话绑定的范式（未绑定则回落默认 default.yaml）
        paradigm_path = None
        stored_paradigm = all_sessions.get(session_id, {}).get("paradigm")
        if stored_paradigm:
            from src.utils.paradigm_api import resolve_paradigm_path

            paradigm_path = resolve_paradigm_path(stored_paradigm)

        self._agent = Agent(
            session_id=session_id,
            initial_history=history,
            name=name,
            save_callback=self._notify_save,
            paradigm_path=paradigm_path,
            defer_system_prompt=SessionStore.is_session_draft(session_id),
        )

        # 恢复 Token 进度（权威来源为会话 meta.json，而非不含该字段的 index.json）
        if session_id in all_sessions:
            self._agent.window_token = SessionStore.get_session_window_token(session_id)
            # 恢复本会话累计消耗（主/子分支聚合后取主干值）
            self._agent.consumed_tokens = SessionStore.get_session_consumed_tokens(
                session_id
            )["main"]

        self._sensor_thread = threading.Thread(
            target=self._agent.sensor, daemon=True, name="AgentSensorThread"
        )
        self._sensor_thread.start()

        self._notify_save()
        print(f"[Info][Agent] Agent started; mounted session: {session_id}")
        return session_id

    def shutdown_agent(self):
        if self._agent:
            self._agent.stop()
            self._notify_save()
        if self._sensor_thread and self._sensor_thread.is_alive():
            self._sensor_thread.join(timeout=3.0)

    def get_agent(self):
        """暴露当前挂载的 Agent（未初始化时为 None）。"""
        return self._agent

    # ==========================================
    # 1.1 会话切换的内部原子操作
    # ==========================================
    def _wait_until_idle(self, message: str) -> None:
        """阻塞等待 Agent 释放资源，确保会话/分支切换安全。"""
        if self._agent.state != "idle":
            print(message)
            while self._agent.state != "idle":
                time.sleep(0.5)

    def _adopt_session(
        self,
        session_id: str,
        history: list,
        window_token: int,
        consumed_tokens: int,
        draft=None,
    ) -> None:
        """在历史锁内一次性切换当前会话的上下文与配额。

        draft 非 None 时同步草稿待构建状态；None 表示调用方不需要改动它。
        """
        with self._agent._history_lock:
            self._agent.session_id = session_id
            self._agent.current_history = history
            self._agent.window_token = window_token
            self._agent.consumed_tokens = consumed_tokens
            if draft is not None:
                self._agent._prompt_pending = bool(draft) and not history
            self._last_saved_sig = _history_sig(history)

    # ==========================================
    # 2. 交互与通信 (Interaction)
    # ==========================================
    def agent_force_push(self, content: str, type: str = "user", source: str = ""):
        """代替外部直接调用 agent.force_push，实现完美封装"""
        if not self._agent:
            self.init_agent()
        self._agent.force_push(content, type=type, source=source)
        return True

    def agent_force_push_batch(self, events: list, source: str = ""):
        """批量强制推送消息，避免被 sensor 线程在中间截断"""
        if not self._agent:
            self.init_agent()
        self._agent.force_push_batch(events, source=source)
        return True

    def agent_force_interrupt(self):
        """🌟 人类强制打断：掐断正在执行的工具（子进程物理 terminate）并隔离旧响应"""
        if not self._agent:
            return False
        self._agent.force_interrupt()
        return True

    # ==========================================
    # 3. 会话控制 (Session Commands)
    # ==========================================
    def switch_session(self, target_session_id: str):
        """原 checkout_session：切换到指定会话"""
        if not self._agent:
            self.init_agent(session_id=target_session_id)
            return True

        # [Create] 新增：如果是当前会话，直接秒回，什么都不做
        if self._agent.session_id == target_session_id:
            return True

        self._wait_until_idle(
            "[Info][Agent] Waiting for agent to release resources before switching session..."
        )

        self._notify_save()

        new_history = SessionStore.load_session_history(target_session_id)
        all_sessions = SessionStore.get_all_sessions()

        self._adopt_session(
            target_session_id,
            new_history,
            SessionStore.get_session_window_token(target_session_id),
            SessionStore.get_session_consumed_tokens(target_session_id)["main"],
            draft=SessionStore.is_session_draft(target_session_id),
        )

        # 载入该会话绑定的范式（未绑定则回落默认 default.yaml）
        from src.utils.paradigm_api import resolve_paradigm_path

        stored_paradigm = all_sessions.get(target_session_id, {}).get("paradigm")
        self._agent.hook_handler.load_config(resolve_paradigm_path(stored_paradigm))

        self._agent.model.bind_task(target_session_id, "AgentMain")
        print(f"[Info][Session] Checked out: {target_session_id}")
        return True

    def new_session(
        self, branch_alias=None, paradigm=None, project_id=None, draft=False
    ):
        """原 create_clean_session：开启一个全新的空白会话（可指定范式与所属项目）。

        project_id 非空时，项目文档库块随系统提示词构建注入；压缩重建后仍会自动保留。

        draft=True 时只落盘空会话并标记 draft，系统提示词延迟到首条有效消息到达时构建。
        """
        if not self._agent:
            self.init_agent()

        self._wait_until_idle(
            "[Info][Agent] Waiting for agent to finish the current reply..."
        )

        self._notify_save()

        from src.utils.paradigm_api import (
            assert_chat_paradigm,
            get_pinned_paradigm,
            resolve_paradigm_path,
        )

        # 未显式指定时优先使用用户固定（大头针）的 AgentLoop
        if not paradigm:
            paradigm = get_pinned_paradigm() or None
        assert_chat_paradigm(paradigm)
        paradigm_path = resolve_paradigm_path(paradigm)

        if draft:
            new_id = SessionStore._generate_id()
            SessionStore.save_session(
                session_id=new_id,
                history=[],
                parent_id=None,
                alias=branch_alias or "新建会话",
                paradigm=paradigm,
                project_id=project_id or None,
                draft=True,
            )
            self._adopt_session(new_id, [], 0, 0, draft=True)
            self._agent.hook_handler.load_config(paradigm_path)
            self._agent.model.bind_task(new_id, "AgentMain")
            # 任一时刻只保留一份未发送草稿：换到项目内/默认区新建时回收上一份
            try:
                SessionStore.delete_empty_drafts(keep_id=new_id)
            except Exception as e:
                print(f"[Warn][Session] Failed to recycle old draft: {e}")
            print(f"[Info][Session] Created draft session: {new_id}")
            return new_id

        from src.agent.agent import Agent as TempAgent

        temp_agent = TempAgent(
            session_id=SessionStore._generate_id(),
            initial_history=[],
            paradigm_path=paradigm_path,
        )
        fresh_prompt = temp_agent._build_system_prompt(project_id=project_id)

        new_id = SessionStore._generate_id()
        clean_history = [{"role": "system", "content": fresh_prompt}]

        SessionStore.save_session(
            session_id=new_id,
            history=clean_history,
            parent_id=None,
            alias=branch_alias,
            paradigm=paradigm,
            project_id=project_id or None,
        )

        self._adopt_session(new_id, clean_history, 0, 0, draft=False)

        # 新会话立刻按所选范式工作（未选则默认 default.yaml）
        self._agent.hook_handler.load_config(paradigm_path)

        self._agent.model.bind_task(new_id, "AgentMain")
        print(f"[Info][Session] Created clean new branch: {new_id}")
        return new_id

    def switch_paradigm(self, session_id, paradigm=None):
        """会话暂停时热切换 Agent Loop：只替换 Hook 循环逻辑，绝不重建系统提示词（保住 KV Cache）。"""
        if not self._agent:
            self.init_agent(session_id=session_id)

        if self._agent.session_id != session_id:
            raise ValueError("只能切换当前活跃会话的范式")
        if self._agent.state != "idle":
            raise ValueError("Agent 正在忙，请稍后再切换范式")

        from src.utils.paradigm_api import assert_chat_paradigm, resolve_paradigm_path

        assert_chat_paradigm(paradigm)
        path = resolve_paradigm_path(paradigm)
        self._agent.hook_handler.load_config(path)  # 仅热替换 hooks/循环配置

        SessionStore.set_session_paradigm(
            session_id,
            paradigm.strip()
            if isinstance(paradigm, str) and paradigm.strip()
            else None,
        )
        print(f"[Info][Paradigm] Session {session_id} switched paradigm: {path}")
        return path

    def branch_session(self, branch_alias=None):
        """原 branch_current_session：基于当前进度衍生新分支"""
        if not self._agent:
            self.init_agent()

        self._wait_until_idle(
            "[Info][Agent] Waiting for agent to finish the current reply before branching..."
        )

        self._notify_save()
        safe_history = self._agent.get_history()
        current_token = self._agent.window_token
        current_consumed = self._agent.consumed_tokens

        # 分支继承当前会话绑定的范式（仅在非默认范式时记录）
        inherit_paradigm = None
        current_path = getattr(
            getattr(self._agent, "hook_handler", None), "paradigm_path", None
        )
        if current_path:
            base = os.path.splitext(os.path.basename(current_path))[0]
            if base and base.lower() not in ("default", "paradigm"):
                inherit_paradigm = base

        # 分支留在源会话所属项目（系统提示已随历史一并继承，不再重复注入记忆块）
        source_project = SessionStore.get_session_project(self._agent.session_id)

        # 未显式命名时，分支沿用源会话在列表里的名字并追加「（分支）」
        if not branch_alias:
            source_alias = (
                SessionStore.get_all_sessions()
                .get(self._agent.session_id, {})
                .get("alias")
            )
            branch_alias = f"{source_alias or self._agent.session_id}（分支）"

        new_id = SessionStore.create_branch(
            current_session_id=self._agent.session_id,
            current_history=safe_history,
            branch_alias=branch_alias,
            paradigm=inherit_paradigm,
            window_token=current_token,
            consumed_tokens=current_consumed,
            project_id=source_project,
        )

        new_history = SessionStore.load_session_history(new_id)

        self._adopt_session(
            new_id, new_history, current_token, current_consumed, draft=False
        )

        self._agent.model.bind_task(new_id, "AgentMain")
        print(
            f"[Info][Session] Created and checked out new branch: {new_id} ({branch_alias})"
        )
        return new_id

    def delete_session(self, session_id: str):
        """新增：安全删除会话（支持新的文件夹结构）"""
        # 1. 拦截正在运行的会话删除
        if self._agent and self._agent.session_id == session_id:
            raise ValueError("不能删除当前正在活跃的会话")

        # 2. 删除会话文件夹并同步索引
        SessionStore.delete_session(session_id)
        return True

    # ==========================================
    # 4. 数据读取 (Queries - 给 API 和前端使用)
    # ==========================================
    def get_chat_history(self, session_id: str = None, branch_id: str = "main"):
        if not self._agent:
            self.init_agent()

        # 活跃会话优先取内存最新状态，其余按分支从磁盘加载
        if branch_id == "main" and (
            not session_id or session_id == self._agent.session_id
        ):
            current = self._agent.get_history()
        else:
            current = SessionStore.load_session_history(session_id, branch_id=branch_id)

        # 前端展示完整历史：压缩归档 + 压缩标记 + 当前窗口；
        # 模型侧仍只读取当前窗口（load_session_history 未拼接归档）。
        return compose_display_history(
            SessionStore.load_session_archives(session_id, branch_id=branch_id),
            current,
        )

    def get_session_list(self):
        return SessionStore.get_all_sessions()

    def get_active_session_id(self):
        return self._agent.session_id if self._agent else None

    # ==========================================
    # 5. 热重载控制 (Hot Reload)
    # ==========================================
    def reload_model(self):
        """热更新主 Agent 的模型配置"""
        if self._agent:
            print("[Info][Model] Model config changed; reloading main agent model...")
            from src.model import AgentModel
            from src.utils.config import get_agent_model

            # 1. 释放旧的 API Key 和并发锁资源
            if hasattr(self._agent, "model") and self._agent.model:
                self._agent.model.unbind()

            # 2. 重新初始化 AgentModel（其内部会重新调用 get_model_config() 读盘）
            try:
                self._agent.name = get_agent_model()
                self._agent.model = AgentModel(self._agent.session_id)
                self._agent.model.bind_task(self._agent.session_id, "AgentMain")
                print("[Info][Model] Main agent model reloaded.")
            except Exception as e:
                print(f"[Error][Model] Reload failed; check model config: {e}")

    # ==========================================
    # 内部私有方法
    # ==========================================
    def _notify_save(self):
        if self._agent:
            safe_history = self._agent.get_history()
            sig = _history_sig(safe_history)
            # 内容没变时不再落盘：避免切会话/启动时刷新 updated_at，把旧会话顶到列表最前面
            if sig == self._last_saved_sig:
                return
            SessionStore.save_session(
                self._agent.session_id,
                safe_history,
                window_token=self._agent.window_token,
                consumed_tokens=self._agent.consumed_tokens,
            )
            self._last_saved_sig = sig


# 全局单例和兼容形式导出
manager = AgentManager()


def get_agent():
    return manager.get_agent()
