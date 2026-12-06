# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""AgentLoop（范式）校验器 —— 格式 / 功能 / 关键词汇 三重校验。

本文件同时承担两个角色（单一事实来源，逻辑不会漂移）：
1. 宿主侧权威校验：合并网关调用 ``validate_agentloop_file``，未全绿禁止合并；
2. 沙盒自测脚本：工厂会把本文件逐字拷贝为沙盒里的 ``evals/validate.py``，
   直接 ``uv run evals/validate.py`` 即可离线自查。

因此本文件禁止依赖任何包内相对导入，只用标准库 + pyyaml。
"""

import json
import os
import re
import sys

try:
    import yaml
except ImportError:  # 沙盒裸 python 环境下给出可读提示
    print(
        "[Error] Missing dependency pyyaml; run this script with `uv run evals/validate.py`"
    )
    sys.exit(2)


# ==========================================
# 专有词汇表（关键词汇校验的白名单）
# ==========================================

# hooks 的键 = 阶段名（stage）
STAGES = {
    "on_build_system_prompt",
    "on_input_received",
    "on_loop_start",
    "on_loop_epoch",
    "on_tools_executed",
    "on_loop_end",
}

# 旧阶段名 → 新阶段名；校验时按新名处理并提示迁移
STAGE_ALIASES = {"on_tool_calling": "on_tools_executed"}

# 会拦住循环结束、max_count 有意义的阶段（只有退出检查）
BLOCKING_STAGES = {"on_loop_end"}

# 每条 hook 的键 = 动作名（action） → 必填参数列表
ACTIONS = {
    "injection": ["content"],
    "skill_info": ["skills"],
    "mcp_info": ["mcp_servers"],
    "search": ["query"],
    "tool_use_check": ["name"],
    "keyword_check": ["keyword"],
    "file_operation": ["action"],
    "command_run": ["command"],
}

# file_operation 的 action 取值白名单
FILE_OPERATIONS = {"read", "exist_check", "write_in", "add_in", "delete"}

# file_operation 中属于「检查」的 action（write_in / add_in 是写操作，不做通过/不通过判定）
FILE_CHECK_OPS = {"read", "exist_check", "delete"}

# 宿主原生工具白名单：tool_use_check.name 只能是这些；
# 外部拓展工具（MCP）不是原生工具，须经 CallMCP 的参数检查，不能直接写进 name。
NATIVE_TOOLS = {
    "FileSystem",
    "Bash",
    "BrainStorm",
    "CallMCP",
    "Memo",
    "Request",
    "Search",
    "Fetch",
    "Task",
    "KernelUpgrade",
}

# 可被 @引用 的符号（injection.content 内）
REF_ALIASES = {
    "@RULES",
    "@SOUL",
    "@MEMORY",
    "@SYS",
    "@USERQUERY",
    "@TASKSPACE",
    "@PLAN",
    "@BUDGET",
    "@MEMO",
}

# 顶层必填字段（硬性）：缺失直接判 error
REQUIRED_TOP = ["name", "hooks"]
# 顶层建议字段（软性）：缺失只判 warn
RECOMMENDED_TOP = ["description"]
# enable 取值白名单：main（聊天范式）/ worker（后台派发）
ENABLE_MODES = {"main", "worker"}


def _check(checks, title, ok, level, detail=""):
    checks.append({"title": title, "ok": bool(ok), "level": level, "detail": detail})
    return bool(ok)


def validate_agentloop_doc(doc, expected_name=None):
    """校验一个已解析的 agentloop dict，返回结构化报告。

    Returns:
        {"checks": [...], "errors": int, "warnings": int, "ok": bool}
    """
    checks = []

    # ---- 格式校验 ----
    if not isinstance(doc, dict):
        _check(
            checks, "YAML 顶层为映射对象", False, "error", "顶层必须是 key: value 映射"
        )
        return _report(checks)
    _check(checks, "YAML 顶层为映射对象", True, "error")

    for key in REQUIRED_TOP:
        if key not in doc:
            _check(
                checks,
                f"必填字段 `{key}` 存在",
                False,
                "error",
                f"缺少顶层字段 `{key}`",
            )
    for key in RECOMMENDED_TOP:
        if key not in doc:
            _check(checks, f"建议字段 `{key}` 存在", False, "warn", f"建议补齐 `{key}`")

    if "path" in doc:
        _check(
            checks,
            "顶层 `path` 已移除",
            False,
            "warn",
            "path 不再参与 AgentLoop 执行，请删除该字段（文件操作里的 path 不受影响）。",
        )

    name = doc.get("name")
    if expected_name and name and str(name) != expected_name:
        _check(
            checks,
            "name 与文件名一致",
            False,
            "error",
            f"name={name!r}，文件名={expected_name!r}（市场安装以文件名作标识）",
        )
    elif expected_name and name:
        _check(checks, "name 与文件名一致", True, "error")

    retry = doc.get("loop_end_max_retry")
    if retry is not None:
        if not isinstance(retry, int) or isinstance(retry, bool):
            _check(
                checks,
                "loop_end_max_retry 为整数",
                False,
                "warn",
                f"当前 {retry!r}",
            )
        elif retry < 0:
            _check(
                checks,
                "loop_end_max_retry 为非负整数",
                False,
                "error",
                f"当前 {retry!r}；负数会让第一次失败就被强制放行",
            )

    enable = doc.get("enable")
    if enable is not None:
        values = enable if isinstance(enable, list) else [enable]
        valid = (
            isinstance(enable, (str, list))
            and bool(values)
            and all(isinstance(v, str) and v in ENABLE_MODES for v in values)
        )
        _check(
            checks,
            "enable 为 main / worker",
            valid,
            "error",
            f"当前 {enable!r}；合法值：main、worker 或二者组成的数组"
            "（缺省按 main 处理，非法值会被忽略）",
        )

    model = doc.get("model")
    if model is not None and model != "":
        _check(
            checks,
            "model 为模型名字符串",
            isinstance(model, str),
            "warn",
            f"当前 {model!r}；应为 model.json models 列表中的模型 id",
        )

    # ---- 关键词汇 + 功能校验（hooks）----
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict) or not hooks:
        _check(
            checks, "hooks 为非空映射", False, "error", "hooks 必须是非空阶段→动作映射"
        )
        return _report(checks)
    _check(checks, "hooks 为非空映射", True, "error")

    enable_modes = _enable_modes(enable)
    if "main" in enable_modes and _uses_ref(hooks, "@TASKSPACE"):
        _check(
            checks,
            "@TASKSPACE 仅适用于 worker",
            False,
            "error",
            "enable 含 main（或省略，默认 main）时无法解析 @TASKSPACE；"
            "该引用只在后台 Worker 的专属工作目录里有效。请改为 worker，或移除该引用。",
        )

    for raw_stage, actions in hooks.items():
        stage = STAGE_ALIASES.get(raw_stage, raw_stage)
        if raw_stage != stage:
            _check(
                checks,
                f"阶段 `{raw_stage}` 已改名",
                False,
                "warn",
                f"请改用 `{stage}`；旧名本次按新名处理。",
            )
        if stage not in STAGES:
            _check(
                checks,
                f"阶段 `{stage}` 属于白名单",
                False,
                "error",
                f"未知阶段，合法值：{sorted(STAGES)}",
            )
            continue
        _check(checks, f"阶段 `{stage}` 属于白名单", True, "error")

        if not isinstance(actions, list):
            _check(checks, f"`{stage}` 为动作数组", False, "error", "值必须是数组")
            continue

        for j, task in enumerate(actions):
            if not isinstance(task, dict) or len(task) != 1:
                _check(
                    checks,
                    f"`{stage}`[{j}] 为单键对象",
                    False,
                    "error",
                    "每个 hook 必须是 {action: {参数}} 的单键对象",
                )
                continue
            action = next(iter(task))
            params = task[action]
            if action not in ACTIONS:
                _check(
                    checks,
                    f"动作 `{action}` 属于白名单",
                    False,
                    "error",
                    f"未知动作，合法值：{sorted(ACTIONS)}",
                )
                continue
            _check(checks, f"动作 `{action}` 属于白名单", True, "error")

            if params is not None and not isinstance(params, dict):
                _check(
                    checks,
                    f"`{stage}`[{j}].{action} 参数为对象",
                    False,
                    "error",
                    "参数必须是映射对象",
                )
                continue
            params = params or {}

            for req in ACTIONS[action]:
                if req not in params:
                    _check(
                        checks,
                        f"动作 `{action}` 含必填参数 `{req}`",
                        False,
                        "error",
                        f"{action} 缺少参数 `{req}`",
                    )

            if action == "tool_use_check":
                tname = params.get("name")
                if isinstance(tname, str) and tname not in NATIVE_TOOLS:
                    _check(
                        checks,
                        "tool_use_check.name 属于原生工具白名单",
                        False,
                        "warn",
                        f"{tname!r} 不是宿主原生工具；外部 MCP 工具请改用 name='CallMCP' 并检查其 tool_name 参数"
                        f"（合法值：{sorted(NATIVE_TOOLS)}）",
                    )
                if stage == "on_tools_executed" and (
                    "failed_prompt" in params or "max_count" in params
                ):
                    _check(
                        checks,
                        "on_tools_executed 的 tool_use_check 只注入使用提示",
                        False,
                        "warn",
                        "该阶段不拦截循环；failed_prompt / max_count 不会生效，请删除，"
                        "用 successed_prompt 说明检测到的工具调用。",
                    )
                if stage == "on_loop_end" and "successed_prompt" in params:
                    _check(
                        checks,
                        "on_loop_end 的 tool_use_check 通过即静默放行",
                        False,
                        "warn",
                        "该阶段通过时会清空提示；successed_prompt 不会生效，请改用 failed_prompt。",
                    )

            if action in ("skill_info", "mcp_info"):
                mode = params.get("type")
                if mode is not None and mode not in ("info", "full"):
                    _check(
                        checks,
                        f"{action}.type 属于 info / full",
                        False,
                        "error",
                        f"未知 type={mode!r}，合法值：info（描述/工具名）、full（全文/工具详情）",
                    )

            if "delay" in params and "interval" in params:
                _check(
                    checks,
                    f"{action}.delay 与 interval 互斥",
                    False,
                    "error",
                    f"delay={params.get('delay')!r}、interval={params.get('interval')!r}；"
                    "一个动作只能选一种触发方式",
                )

            if action == "command_run":
                if "args" in params:
                    raw_args = params.get("args")
                    valid_args = isinstance(raw_args, list) and all(
                        isinstance(item, str) for item in raw_args
                    )
                    _check(
                        checks,
                        f"{action}.args 为字符串数组",
                        valid_args,
                        "error",
                        f'args 必须是 JSON 字符串数组（如 ["--flag", "value"]），'
                        f"收到: {raw_args!r}",
                    )
                for legacy in ("return_log", "failed_prompt", "successed_prompt"):
                    if legacy in params:
                        _check(
                            checks,
                            f"{action}.{legacy} 已移除",
                            False,
                            "warn",
                            "command_run 只负责把命令交给终端执行，不再回传输出，"
                            "也不参与通过/不通过判断；该字段不会生效，请删除。",
                        )

            if "max_count" in params:
                raw_max = params.get("max_count")
                valid_max = (
                    isinstance(raw_max, int)
                    and not isinstance(raw_max, bool)
                    and raw_max >= 0
                ) or (isinstance(raw_max, str) and raw_max.isdigit())
                _check(
                    checks,
                    f"{action}.max_count 为非负整数",
                    valid_max,
                    "error",
                    f"未知 max_count={raw_max!r}；它表示一轮内允许检查不通过的最大次数，"
                    "默认 1，超过即放弃拦截",
                )
                valid_position = stage in BLOCKING_STAGES and _is_check_action(
                    action, params
                )
                _check(
                    checks,
                    f"{action}.max_count 用在会拦流程的检查动作上",
                    valid_position,
                    "warn",
                    "max_count 仅在 on_loop_end 的检查动作上生效；当前位置会被忽略",
                )

            if action == "file_operation":
                op = params.get("action")
                if op is not None and op not in FILE_OPERATIONS:
                    _check(
                        checks,
                        "file_operation.action 属于白名单",
                        False,
                        "error",
                        f"未知 action={op!r}，合法值：{sorted(FILE_OPERATIONS)}",
                    )
                if "path" not in params:
                    _check(
                        checks,
                        "file_operation 含 `path`",
                        False,
                        "warn",
                        "缺少 path，运行时会退化到空路径",
                    )
                if "successed_prompt" in params:
                    _check(
                        checks,
                        "file_operation.successed_prompt 已移除",
                        False,
                        "warn",
                        "file_operation 只在失败时注入 failed_prompt，成功提示会被忽略；请删除该字段。",
                    )

            # 检查类动作：产出就是提示词
            prompt_key = _required_prompt_key(action, params, stage)
            if prompt_key and not _has_text(params.get(prompt_key)):
                _check(
                    checks,
                    f"检查类动作 `{action}` 写了 {prompt_key}",
                    False,
                    "warn",
                    f"{action} 未写 failed_prompt：检查不通过时不会有任何提示注入给模型"
                    "（挂在 on_input_received 上更是毫无效果）。"
                    "除非它只当「纯放行的闸门」用，否则请补 failed_prompt",
                )

            if "expect" in params:
                _check(
                    checks,
                    f"{action}.expect 已废弃",
                    False,
                    "warn",
                    "检查类动作统一按“期望成功”处理；expect 会被忽略。请删除该字段，"
                    "把逆向结束条件改写成正向检查。",
                )

            # 关键词汇：@引用 符号白名单
            for bad in _unknown_refs(params):
                _check(
                    checks,
                    f"@引用 `{bad}` 已登记",
                    False,
                    "warn",
                    f"未登记的 @符号（可能是拼写错误）：{bad}",
                )

    return _report(checks)


def _has_text(value):
    """参数是否给了非空文本。"""
    return bool(str(value or "").strip())


def _enable_modes(raw):
    """归一 enable；省略时按默认 main 处理。"""
    if raw is None:
        return {"main"}
    values = raw if isinstance(raw, (list, tuple, set)) else [raw]
    modes = {str(value) for value in values if isinstance(value, str)}
    return modes or {"main"}


def _is_check_action(action, params):
    """动作是否属于“通过/不通过 + 提示词”一类检查。"""
    if action in ("tool_use_check", "keyword_check", "skill_info", "mcp_info"):
        return True
    if action == "file_operation":
        return params.get("action") in FILE_CHECK_OPS
    return False


def _required_prompt_key(action, params, stage=None):
    """检查类动作真正会生效的提示字段；非检查动作返回 None。

    `on_tools_executed` 的 tool_use_check 只注入「已使用该工具」的成功提示，
    不要求 failed_prompt（未命中时静默放行）。
    """
    if action == "tool_use_check" and stage == "on_tools_executed":
        return None
    return "failed_prompt" if _is_check_action(action, params) else None


def _refs_in(value):
    """收集参数值里形如 @XXX 的引用符号。"""
    refs = set()

    def walk(item):
        if isinstance(item, str):
            for token in item.replace("\n", " ").split():
                if token.startswith("@"):
                    base = token.split("/")[0].split("\\")[0].strip(",.;:，。：；")
                    if base:
                        refs.add(base)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)

    walk(value)
    return refs


def _uses_ref(value, alias):
    return alias in _refs_in(value)


def _unknown_refs(params):
    """在参数值里扫描形如 @XXX 的引用，返回未登记符号的集合。"""
    unknown = set()
    for ref in _refs_in(params):
        if ref in REF_ALIASES:
            continue
        # @MEMO3 / @MEMO10 这类带条数的短期记忆引用
        if re.fullmatch(r"@MEMO\d{1,2}", ref):
            continue
        unknown.add(ref)
    return unknown


def _report(checks):
    errors = sum(1 for c in checks if c["level"] == "error" and not c["ok"])
    warnings = sum(1 for c in checks if c["level"] == "warn" and not c["ok"])
    return {"checks": checks, "errors": errors, "warnings": warnings, "ok": errors == 0}


def validate_agentloop_file(path, expected_name=None):
    """读取并校验一个 agentloop 文件，返回结构化报告。"""
    checks = []
    if not os.path.isfile(path):
        _check(checks, "文件存在", False, "error", f"未找到 {path}")
        return _report(checks)
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception as e:
        _check(checks, "YAML 可解析", False, "error", f"解析失败：{e}")
        return _report(checks)
    _check(checks, "YAML 可解析", True, "error")
    res = validate_agentloop_doc(doc, expected_name)
    res["checks"] = checks + res["checks"]
    res["errors"] = sum(
        1 for c in res["checks"] if c["level"] == "error" and not c["ok"]
    )
    res["warnings"] = sum(
        1 for c in res["checks"] if c["level"] == "warn" and not c["ok"]
    )
    res["ok"] = res["errors"] == 0
    return res


def _locate_config():
    """沙盒自测用：在父目录里找唯一的 *.yaml/*.yml。"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cands = sorted(
        f
        for f in os.listdir(root)
        if f.endswith((".yaml", ".yml")) and not f.startswith(".")
    )
    if len(cands) >= 1:
        path = os.path.join(root, cands[0])
        return path, os.path.splitext(cands[0])[0]
    return None, None


def _print_report(title, report):
    print("=" * 56)
    print(title)
    print("=" * 56)
    for c in report["checks"]:
        if c["ok"]:
            mark = "PASS"
        elif c["level"] == "error":
            mark = "FAIL"
        else:
            mark = "WARN"
        line = f"  {mark} [{c['level']}] {c['title']}"
        if not c["ok"] and c["detail"]:
            line += f" - {c['detail']}"
        print(line)
    print(
        f"\nErrors: {report['errors']}, warnings: {report['warnings']}, "
        f"result: {'PASS' if report['ok'] else 'FAIL'}"
    )
    return report["ok"]


def main():
    path, name = _locate_config()
    if not path:
        print("[Error] No agentloop YAML found in sandbox root (*.yaml/*.yml)")
        return 1
    report = validate_agentloop_file(path, expected_name=name)
    ok = _print_report(f"AgentLoop validation: {os.path.basename(path)}", report)

    # 落盘结论，供宿主/前端读取
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "validation.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    except OSError:
        pass

    print(
        "\nFix failed checks and rerun; once all pass, request merge via "
        "KernelUpgrade(action='merge', type='agentloop')."
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
