import json
import os
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from src.agent.hook_config import default_paradigm_path, read_paradigm_config
from src.agent.hook_paths import get_gpu_info, get_system_info, resolve_hook_path
from src.agent.hook_refs import build_ref_re, expand_refs, resolve_ref_content
from src.utils.config import (
    BASE_DIR,
    PURRCAT_DIR,
    AGENT_VM_DIR,
    SYSTEM_RULES_DIR,
    SOUL_MD_PATH,
    PARADIGMS_DIR,
    get_model_max_token,
)
from src.utils.context_budget import format_context_budget
from src.utils.terminal_session import run_command
from src.agent.session_store import SessionStore

# Agent Loop（PARADIGM）配置：
# 多个 loop 存放于 ~/.purrcat/paradigms/，其中 default.yaml 是默认 Agent Loop
USER_PARADIGM_PATH = os.path.join(PARADIGMS_DIR, "default.yaml")  # 用户默认 Agent Loop
DEFAULT_PARADIGM_PATH = os.path.join(SYSTEM_RULES_DIR, "default.yaml")  # 仅作读取兜底

# 符号 → 绝对路径 映射（default.yaml 里用 @符号 引用文件）
PATH_ALIASES = {
    "@RULES": os.path.join(SYSTEM_RULES_DIR, "RULES.md"),
    "@SOUL": SOUL_MD_PATH,
}


# 可以在参数里被展开成「内容」的引用符号（@RULES/@SOUL 文件符号 + @MEMORY 画像 + @SYS + ...）
# @MEMO 支持 @MEMO / @MEMO3 形式，注入最近 n 条 short_term（默认 5）。
CONTENT_ALIASES = tuple(PATH_ALIASES.keys()) + (
    "@MEMORY",
    "@SYS",
    "@USERQUERY",
    "@PLAN",
    "@BUDGET",
    "@MEMO",
)
_REF_RE = build_ref_re(CONTENT_ALIASES)


def _expand_refs(value, resolve, ref_re=None):
    """把钩子参数里的 @引用 展开成具体内容，返回新对象，不改动原始配置。

    ref_re: 引用正则；缺省用模块级 _REF_RE（兼容主循环），harness 会传入含动态别名的实例正则。
    """
    return expand_refs(value, resolve, ref_re or _REF_RE)


def _default_paradigm_path() -> str:
    """优先 paradigms/default.yaml；读不到时用默认模板就地生成，然后再读取。"""
    return default_paradigm_path(
        USER_PARADIGM_PATH, PARADIGMS_DIR, DEFAULT_PARADIGM_PATH
    )


SEARCH_LIMIT_DEFAULT = 5
SEARCH_LIMIT_MAX = 15
# 与 src.tool.search.search.DEFAULT_MIN_SCORE 保持一致（此处不直接 import，避免启动期加载检索依赖）
SEARCH_MIN_SCORE_DEFAULT = 0.30


def _parse_search_limit(raw) -> int:
    """解析 search 的 limit：非法值回退默认，结果夹紧到 1–15。"""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return SEARCH_LIMIT_DEFAULT
    return max(1, min(value, SEARCH_LIMIT_MAX))


def _parse_search_min_score(raw) -> float:
    """解析 search 的 min_score：非法值回退默认，结果夹紧到 0–1。"""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return SEARCH_MIN_SCORE_DEFAULT
    return max(0.0, min(value, 1.0))


# 会真正拦住循环结束的阶段；max_count 只在这里生效
BLOCKING_CHECK_STAGES = ("on_loop_end",)

# 旧阶段名 → 新阶段名；只用于兼容既有范式
STAGE_ALIASES = {"on_tool_calling": "on_tools_executed"}


def _parse_max_count(raw, default: int = 1) -> int:
    """解析检查类动作的 max_count：非法值回退默认，结果夹紧到 0–100。"""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(0, min(value, 100))


def _is_check_action(action_type: str, params: dict) -> bool:
    """与校验器保持一致：判断动作是否属于“通过/不通过 + 提示词”一类检查。"""
    if action_type in ("tool_use_check", "keyword_check", "skill_info", "mcp_info"):
        return True
    if action_type == "file_operation":
        return params.get("action") in ("read", "exist_check", "delete")
    return False


class HookHandler:
    def __init__(self, paradigm_path=None, config_dict=None):
        # 动态别名（供 harness 注入 @TASKSPACE 等场景专用引用）
        self.extra_path_aliases = {}  # 别名 → host 路径（file_operation 用）
        self.extra_content_aliases = {}  # 别名 → 内容字符串（非 file_operation 参数展开用）
        self._ref_re = self._build_ref_re()
        # 检查类动作在本轮内累计未通过次数；on_loop_epoch=1 时清零
        self._check_fail_counts = {}

        # 直接以内存 dict 构造（harness 传入 YAML 解析结果），跳过文件加载
        if config_dict is not None:
            self.paradigm_path = paradigm_path or "<inline>"
            self.config = config_dict if isinstance(config_dict, dict) else {}
            self.hooks = self.config.get("hooks", {}) or {}
            self._normalize_stage_aliases()
            return

        self.paradigm_path = paradigm_path or _default_paradigm_path()
        self.config = {}
        self.hooks = {}
        self.load_config()

    def _build_ref_re(self):
        aliases = CONTENT_ALIASES + tuple(self.extra_content_aliases.keys())
        return build_ref_re(aliases)

    def add_alias(self, alias: str, host_path: str = None, content: str = None):
        """注册动态引用别名（如 @TASKSPACE）。

        host_path: file_operation 里解析为该 host 路径（支持 @ALIAS/sub 前缀拼接）。
        content: 在非 file_operation 参数里展开成的内容（如沙盒可见路径字符串）。
        """
        if host_path is not None:
            self.extra_path_aliases[alias] = host_path
        if content is not None:
            self.extra_content_aliases[alias] = content
        self._ref_re = self._build_ref_re()

    def _normalize_stage_aliases(self):
        """把旧阶段名并入新阶段名，避免既有范式直接失效。"""
        if not isinstance(self.hooks, dict):
            return
        for old, new in STAGE_ALIASES.items():
            if old not in self.hooks:
                continue
            legacy = self.hooks.pop(old)
            print(
                f"[Warn][Paradigm] Stage {old} renamed to {new}; update the paradigm file."
            )
            if not isinstance(legacy, list):
                legacy = [legacy]
            self.hooks.setdefault(new, [])
            self.hooks[new].extend(legacy)

    def load_config(self, path=None):
        if path:
            self.paradigm_path = path
        if os.path.exists(self.paradigm_path):
            try:
                self.config = read_paradigm_config(self.paradigm_path)
                self.hooks = self.config.get("hooks", {})
                self._normalize_stage_aliases()
            except Exception as e:
                print(f"[Warn][Paradigm] Failed to parse default.yaml: {e}")
        else:
            self.config, self.hooks = {}, {}
        self._check_fail_counts = {}

    def get_state(self):
        return {"paradigm_path": self.paradigm_path}

    def load_state(self, state):
        if not state:
            return
        self.paradigm_path = state.get("paradigm_path", self.paradigm_path)
        self.load_config()

    def _should_trigger(self, params, epoch):
        """delay 与 interval 互斥：delay 只跑一次，interval 按间隔跑。"""
        delay = params.get("delay")
        interval = params.get("interval")

        if delay is not None:
            return epoch == delay
        if interval is not None and interval > 0:
            return epoch % interval == 0
        return True

    def execute(self, stage_name, **kwargs):
        """
        统一暴露的路由解析接口
        参数输入: stage_name 和 **kwargs (需包含 epoch, used_tools 等上下文参数)
        """
        epoch = kwargs.get("epoch", 0)
        # 每轮交互从 epoch=1 开始；先清零上一轮累计的检查失败次数
        if stage_name == "on_loop_epoch" and int(epoch or 0) == 1:
            self._check_fail_counts.clear()

        if stage_name not in self.hooks:
            return []

        actions = self.hooks[stage_name]
        results = []
        ref_cache = {}  # @引用 → 内容，同一次 execute 内复用，避免重复读文件

        for action_index, task in enumerate(actions):
            for action_type, params in task.items():
                # @引用展开：file_operation 除外，那里需要原始路径去读文件
                if action_type != "file_operation":
                    params = _expand_refs(
                        params,
                        lambda alias: self._ref_content(alias, kwargs, ref_cache),
                        self._ref_re,
                    )
                if not self._should_trigger(params, epoch):
                    continue

                # 默认基准返回结构
                res = {"success": True, "inject_prompt": ""}

                # 路由分发
                if action_type == "file_operation":
                    res = self._file_operation(params, **kwargs)
                elif action_type == "injection":
                    res = self._injection(params, **kwargs)
                elif action_type == "command_run":
                    res = self._command_run(params, **kwargs)
                elif action_type == "tool_use_check":
                    res = self._tool_use_check(params, **kwargs)
                elif action_type == "skill_info":
                    res = self._skill_info(params, **kwargs)
                elif action_type == "mcp_info":
                    res = self._mcp_info(params, **kwargs)
                elif action_type == "keyword_check":
                    # in检查：仅「收到输入时」(on_input_received) 这类带 received_messages 的钩子有意义
                    res = self._keyword_check(params, **kwargs)
                elif action_type == "search":
                    res = self._search(params, **kwargs)

                # 「工具执行后」的 tool_use_check 只负责提示「已使用该工具」：
                # 未命中时静默放行，不使用 failed_prompt，也不参与 max_count。
                if (
                    res
                    and stage_name == "on_tools_executed"
                    and action_type == "tool_use_check"
                    and not res.get("success")
                ):
                    res = {"success": True, "inject_prompt": ""}

                # 检查类动作统一按“期望成功”处理：通过放行，不通过拦下并注入提示。
                if res and stage_name == "on_loop_end" and res.get("success"):
                    res["inject_prompt"] = ""

                # 检查类动作的失败次数上限：默认只允许失败 1 次，
                # 超过 max_count 后放弃拦截，避免同一条件在一轮里无限反复报错。
                if (
                    res
                    and stage_name in BLOCKING_CHECK_STAGES
                    and _is_check_action(action_type, params)
                    and not res.get("success")
                ):
                    key = (stage_name, action_index, action_type)
                    count = self._check_fail_counts.get(key, 0) + 1
                    self._check_fail_counts[key] = count
                    max_count = _parse_max_count(params.get("max_count"), 1)
                    if count > max_count:
                        print(
                            f"[Warn][Hook] {stage_name} {action_type} failed "
                            f"{count - 1} time(s), exceeding max_count={max_count}; skipping check."
                        )
                        res["success"] = True
                        res["inject_prompt"] = ""

                if res:
                    results.append(res)

        # on_loop_end 重试次数限制：超过上限则强制放行
        if stage_name == "on_loop_end" and results:
            all_success = all(r.get("success") for r in results)
            if not all_success:
                retry_count = kwargs.get("loop_end_retry", 0)
                max_retry = max(0, int(self.config.get("loop_end_max_retry", 1)))
                if retry_count >= max_retry:
                    print(
                        f"[Warn][Hook] on_loop_end retried {retry_count} time(s), exceeding max {max_retry}; forcing pass."
                    )
                    return [{"success": True, "inject_prompt": ""}]

        return results

    # ==========================================
    # 工具函数区
    # ==========================================

    def _resolve_path(self, path: str, agent=None) -> str:
        """把 PARADIGM 里的路径符号/前缀解析成绝对路径"""
        plan_path = None
        if path == "@PLAN":
            session_id = getattr(agent, "session_id", None)
            if session_id:
                plan_path = SessionStore.get_plan_path(session_id)
        return resolve_hook_path(
            path,
            plan_path=plan_path,
            path_aliases=PATH_ALIASES,
            extra_path_aliases=self.extra_path_aliases,
            agent_vm_dir=AGENT_VM_DIR,
            purrcat_dir=PURRCAT_DIR,
            base_dir=BASE_DIR,
        )

    def _read_plan(self, agent) -> str:
        session_id = getattr(agent, "session_id", None)
        return SessionStore.read_session_plan(session_id) if session_id else ""

    def _ref_content(self, alias, kwargs, cache):
        """取 @引用的展开内容（供非 file_operation 的参数直接引用）。

        - @USERQUERY：仅带 received_messages 的钩子展开，指代本批 type=user 的消息
        - @RULES/@SOUL：读取对应文件内容
        - @MEMORY：读取 memory.db 中按 created_at 升序拼接的用户画像
        - @SYS：现场生成当前系统信息
        - @PLAN：读取当前会话最近一次 BrainStorm 落盘的总计划

        取不到内容时返回 None，参数里的原始 @符号保持不变。
        """
        if alias == "@MEMORY":
            return self._memory_profiles_text()
        return resolve_ref_content(
            alias,
            kwargs,
            cache,
            path_aliases=PATH_ALIASES,
            extra_content_aliases=self.extra_content_aliases,
            system_info=self._get_system_info,
            plan_reader=self._read_plan,
            budget_reader=self._get_context_budget,
            memo_reader=lambda count: self._read_memo_ref(count, kwargs.get("agent")),
        )

    @staticmethod
    def _memory_profiles_text() -> str:
        """读取用户画像全文；记忆库不可用时返回空串，不阻断提示词构建。"""
        try:
            from src.memory import get_store

            return get_store().profiles_text()
        except Exception as exc:
            print(f"[Warn][Memory] Failed to read user profiles: {exc}")
            return ""

    @staticmethod
    def _get_context_budget(agent) -> str:
        """当前上下文使用率：``xx% of xxk``；无 agent 时回退 0%。"""
        if agent is None:
            return format_context_budget(0, 0)
        return format_context_budget(
            getattr(agent, "window_token", 0),
            get_model_max_token(getattr(agent, "name", None)),
        )

    def _file_operation(self, params, **kwargs):
        raw_path = params.get("path", "")
        path = self._resolve_path(raw_path, kwargs.get("agent"))
        action = params.get("action")
        content = params.get("content", "")
        failed_prompt = params.get("failed_prompt", f"文件操作 {action} 失败: {path}")

        res = {"success": True, "inject_prompt": ""}

        try:
            if action == "read":
                if raw_path == "@SYS":
                    # @SYS：不走文件读取，直接注入当前系统信息
                    sys_content = self._get_system_info()
                    res["inject_prompt"] = sys_content
                    res["content"] = sys_content
                elif os.path.exists(path):
                    with open(path, "r", encoding="utf-8") as f:
                        file_content = f.read().strip()
                    res["inject_prompt"] = file_content
                    res["content"] = file_content  # 原样保留 content 字段，满足文档原意
                else:
                    res = {"success": False, "inject_prompt": failed_prompt}

            elif action == "exist_check":
                if not os.path.exists(path):
                    res = {"success": False, "inject_prompt": failed_prompt}

            elif action == "write_in":
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)

            elif action == "add_in":
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(content)

            elif action == "delete":
                if os.path.exists(path):
                    os.remove(path)
                else:
                    res = {"success": False, "inject_prompt": failed_prompt}
        except Exception as e:
            res = {"success": False, "inject_prompt": f"{failed_prompt} (Error: {e})"}

        return res

    def _injection(self, params, **kwargs):
        content = params.get("content", "")
        return {"success": True, "inject_prompt": content, "content": content}

    def _command_run(self, params, **kwargs):
        """把 command + args 交给常驻终端执行，只负责运行，不注入提示。"""
        command = str(params.get("command") or "").strip()
        raw_args = params.get("args")

        if not command:
            print("[Warn][Hook] command_run: empty command; skipped")
            return {"success": True, "inject_prompt": ""}

        if raw_args is None:
            args = []
        elif isinstance(raw_args, (list, tuple)) and all(
            isinstance(item, str) for item in raw_args
        ):
            args = list(raw_args)
        else:
            print(
                "[Warn][Hook] command_run: args must be a list of strings; "
                f"got {type(raw_args).__name__}; skipped"
            )
            return {"success": True, "inject_prompt": ""}

        argv = [command, *args]
        line = (
            subprocess.list2cmdline(argv)
            if sys.platform.startswith("win")
            else shlex.join(argv)
        )
        run_command(line)
        return {"success": True, "inject_prompt": ""}

    def _skill_info(self, params, **kwargs):
        """技能注入：info 只给名称与描述；full 注入整份 SKILL.md 原文。"""
        skill_names = params.get("skills") or []
        if isinstance(skill_names, str):
            skill_names = [skill_names]
        failed_prompt = params.get("failed_prompt", "")
        mode = str(params.get("type") or "info").strip().lower()
        if mode not in ("info", "full"):
            mode = "info"

        if not skill_names:
            return {
                "success": False,
                "inject_prompt": failed_prompt
                or "skill_info: 未配置技能列表（skills）",
            }

        # 懒加载，避免与 skill_helper 产生潜在的 import 环
        from src.utils.skill_helper import get_skill_info, get_skill_markdown

        if mode == "full":
            blocks = []
            for name in skill_names:
                content = get_skill_markdown(str(name)).strip()
                if content:
                    blocks.append(content)
            if not blocks:
                return {
                    "success": False,
                    "inject_prompt": failed_prompt
                    or "skill_info: 主库中未找到任何配置的技能",
                }
            return {
                "success": True,
                "inject_prompt": "【技能全文】\n\n" + "\n\n---\n\n".join(blocks),
            }

        lines = []
        for name in skill_names:
            info = get_skill_info(str(name))
            if info:  # 主库中缺失的技能直接跳过
                lines.append(
                    f"- {info.get('name', name)}：{info.get('description', '')}"
                )

        if not lines:
            return {
                "success": False,
                "inject_prompt": failed_prompt
                or "skill_info: 主库中未找到任何配置的技能",
            }

        parts = ["【部分技能披露】"]
        parts.extend(lines)
        return {"success": True, "inject_prompt": "\n".join(parts)}

    def _mcp_info(self, params, **kwargs):
        """MCP 注入：info 只给工具名；full 额外给描述与参数 schema。"""
        raw_servers = params.get("mcp_servers") or params.get("servers") or []
        if isinstance(raw_servers, str):
            raw_servers = [raw_servers]
        servers = []
        for item in raw_servers:
            name = item.get("name") if isinstance(item, dict) else item
            name = str(name or "").strip()
            if name and name not in servers:
                servers.append(name)

        failed_prompt = params.get("failed_prompt", "")
        mode = str(params.get("type") or "info").strip().lower()
        if mode not in ("info", "full"):
            mode = "info"

        if not servers:
            return {
                "success": False,
                "inject_prompt": failed_prompt
                or "mcp_info: 未配置 MCP 服务器（mcp_servers）",
            }

        try:
            from src.tool.callmcp.schema_manager import load_cached_schemas

            schemas = load_cached_schemas()
        except Exception as exc:
            return {
                "success": False,
                "inject_prompt": failed_prompt or f"mcp_info: 读取 MCP 工具失败: {exc}",
            }

        wanted = set(servers)
        grouped = {}
        order = []
        for entry in schemas:
            server = str(entry.get("server") or "")
            if server not in wanted:
                continue
            if server not in grouped:
                grouped[server] = []
                order.append(server)
            grouped[server].append(entry.get("function") or {})

        if not order:
            return {"success": False, "inject_prompt": failed_prompt}

        if mode == "info":
            lines = ["【MCP 工具名】"]
            for server in order:
                names = [str(fn.get("name") or "") for fn in grouped[server]]
                names = [name for name in names if name]
                lines.append(f"- {server}: {', '.join(names)}")
            return {"success": True, "inject_prompt": "\n".join(lines)}

        lines = ["【MCP 工具详情】"]
        for server in order:
            for fn in grouped[server]:
                name = str(fn.get("name") or "")
                if not name:
                    continue
                desc = str(fn.get("description") or "")
                lines.append(f"- {server}.{name}: {desc}")
                params_schema = fn.get("parameters")
                if params_schema:
                    lines.append(
                        "  parameters: " + json.dumps(params_schema, ensure_ascii=False)
                    )
        return {"success": True, "inject_prompt": "\n".join(lines)}

    @staticmethod
    def _get_gpu_info() -> str:
        """探测 GPU 型号：优先 nvidia-smi，Windows 回退 WMI，均失败返回未知"""
        return get_gpu_info()

    @classmethod
    def _get_system_info(cls) -> str:
        """@SYS：注入当前系统信息（操作系统/主机名/CPU/GPU + AgentVM 绝对路径）"""
        return get_system_info(AGENT_VM_DIR)

    def _tool_use_check(self, params, **kwargs):
        tool_name = params.get("name")
        used_tools = kwargs.get("used_tools", {})

        successed_prompt = params.get("successed_prompt", "")
        failed_prompt = params.get("failed_prompt", "")

        if tool_name not in used_tools:
            return {"success": False, "inject_prompt": failed_prompt}

        parameter_check = params.get("parameter_check")
        if parameter_check:
            args_list = used_tools.get(tool_name, [])
            matched = False
            for args in args_list:
                all_match = True
                for check_item in parameter_check:
                    for key, expected in check_item.items():
                        if args.get(key) != expected:
                            all_match = False
                            break
                    if not all_match:
                        break
                if all_match:
                    matched = True
                    break
            if not matched:
                return {"success": False, "inject_prompt": failed_prompt}

        if not str(successed_prompt).strip():
            if parameter_check:
                successed_prompt = f"已检测到工具调用：{tool_name}（参数条件已满足）。"
            else:
                successed_prompt = f"已检测到工具调用：{tool_name}。"

        return {"success": True, "inject_prompt": successed_prompt}

    def _search(self, params, **kwargs):
        """search 动作：用 query 调 Search 工具检索，把检索结果注入为提示。

        参数：
          query  搜索内容（支持 @USERQUERY 占位符）
          route  搜索路由：skill / mcp / memory / local（技能+MCP）/ web / all
                 （all = 并行搜索 local 与 memory 后合并），默认 local
          limit  每条路由返回的条数，默认 5，范围 1–15
          min_score  置信度阈值，默认 0.30，范围 0–1；对 skill / mcp / local / web
                 以及 memory（事件检索）均生效

        检索结果（含「未找到」与失败原因）统一作为 inject_prompt 注入，
        以便 Agent 判断有无对应能力或历史事件。
        """
        query = str(params.get("query") or "").strip()
        route = str(params.get("route") or "local").strip().lower()
        limit = _parse_search_limit(params.get("limit"))
        min_score = _parse_search_min_score(params.get("min_score"))

        if not query:
            return {"success": False, "inject_prompt": ""}

        if route == "all":
            # local 与 memory 并行检索：互不阻塞，两路都失败才算失败
            with ThreadPoolExecutor(max_workers=2) as pool:
                local_future = pool.submit(
                    self._search_one, "local", query, limit, min_score
                )
                memory_future = pool.submit(
                    self._search_one, "memory", query, limit, min_score
                )
                local_ok, local_text = local_future.result()
                memory_ok, memory_text = memory_future.result()
            return {
                "success": local_ok or memory_ok,
                "inject_prompt": "\n\n".join(
                    text for text in (local_text, memory_text) if text
                ),
            }

        ok, text = self._search_one(route, query, limit, min_score)
        return {"success": ok, "inject_prompt": text}

    def _search_one(self, route, query, limit, min_score=SEARCH_MIN_SCORE_DEFAULT):
        """按单条路由检索，返回 (是否成功, 注入文本)。"""
        try:
            if route == "memory":
                from src.tool.memo.memo import Memo

                res = Memo(
                    action="search",
                    query={
                        "prompt": query,
                        "top_k": limit,
                        "min_score": min_score,
                    },
                )
            else:
                from src.tool.search.search import Search

                res = Search(route=route, query=query, topk=limit, min_score=min_score)
        except Exception as e:
            return False, f"搜索失败({route}): {e}"

        if not isinstance(res, dict):
            return True, str(res)
        meta_type = (res.get("metadata") or {}).get("type")
        return meta_type != "error", str(res.get("content") or "")

    def _keyword_check(self, params, **kwargs):
        """in检查（关键词检查）：只检查本批收到的输入里是否包含关键词。

        参数：
          keyword          关键词
          type             只检查该类型的消息（可为空，为空则不限制类型）
          successed_prompt 命中时注入的提示（可为空）
          failed_prompt    未命中时注入的提示（可为空）

        输入来源是 kwargs["received_messages"]，由「收到输入时」钩子传入，
        一次可能只有 1 条，也可能同批多条；任一命中即算通过。
        """
        keyword = params.get("keyword", "")
        msg_type = params.get("type")
        successed_prompt = params.get("successed_prompt", "")
        failed_prompt = params.get("failed_prompt", "")
        received = kwargs.get("received_messages") or []

        hit = False
        for msg in received:
            if msg_type and msg.get("type") != msg_type:
                continue
            if keyword and keyword in str(msg.get("content", "")):
                hit = True
                break

        if hit:
            return {"success": True, "inject_prompt": successed_prompt}
        return {"success": False, "inject_prompt": failed_prompt}

    @staticmethod
    def _read_memo_ref(count: int, agent) -> str:
        """展开 @MEMO / @MEMO3：注入最近 count 条短期记忆与事件（优先 memo.json 缓存）。"""
        if agent is not None and getattr(agent, "memo", None):
            memo = agent.memo
        else:
            memo = SessionStore.load_global_memo()

        short_lines: list[str] = []
        event_lines: list[str] = []
        for item in memo[-count:]:
            if not isinstance(item, dict):
                continue
            for key, target in (
                ("short_term", short_lines),
                ("event", event_lines),
            ):
                value = item.get(key)
                if isinstance(value, list):
                    target.extend(str(v).strip() for v in value if str(v).strip())
                elif value:
                    target.append(str(value).strip())

        sections = []
        if short_lines:
            sections.append(
                "【短期记忆缓存】\n" + "\n".join(f"- {line}" for line in short_lines)
            )

        if not event_lines:
            # 兼容升级前的缓存：memo.json 里还没有事件时回退事件库
            try:
                from src.memory import get_recent_events

                events = get_recent_events(limit=count)
            except Exception:
                events = []
            for event in reversed(events or []):
                content = str(event.get("content") or "").strip()
                if not content:
                    continue
                created = str(event.get("created_at") or "").strip()
                event_lines.append(f"{content}（{created}）" if created else content)

        if event_lines:
            sections.append(
                "【事件记忆】\n" + "\n".join(f"- {line}" for line in event_lines)
            )

        return "\n\n".join(sections)
