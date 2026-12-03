"""
MCP 进化工厂核心逻辑 (evolve/mcp/factory.py)
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from src.evolve.common.git import commit_paths, ensure_git_repo
from src.evolve.common.templates import write_goal
from src.utils.config import MCP_CONFIG_PATH, DATA_ROOT, AGENT_VM_DIR

MCP_SKILL_DIR = os.path.join(os.path.dirname(__file__), "skill")
GUIDE_DIR_NAME = "guide"


def ensure_mcp_guide(workplace_root: str) -> str:
    """把开发手册拷进沙盒根目录的 guide/，返回目录路径。

    create / upgrade 都会调用；已存在时整目录覆盖，保证读到的是当前仓库里的版本。
    """
    dest = os.path.join(workplace_root, GUIDE_DIR_NAME)
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(MCP_SKILL_DIR, dest)
    return dest


def _skill_template(name: str) -> str:
    """读取 skill/templates/ 下的代码或用例模板。"""
    path = os.path.join(MCP_SKILL_DIR, "templates", name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _hot_reload_after_merge():
    """合并后在后台线程热刷新 Schema 缓存与搜索索引，让新 MCP 立即可被调用/搜索。

    放后台执行是因为 uv run 冷启动可能较慢（建 venv 装依赖），
    不阻塞用户的审批响应；若失败不影响已完成的代码合并与配置写入。
    """

    def _worker():
        try:
            from src.tool.callmcp.schema_manager import refresh_schemas
            from src.tool.search.mcp_search import MCPSearcher, rebuild_vectors_async

            schemas = refresh_schemas()
            MCPSearcher().reload_index()
            rebuild_vectors_async()
            print(
                f"[Info][MCP] Hot reload complete after merge; loaded {len(schemas)} MCP tools"
            )
        except Exception as e:
            print(
                f"[Warn][MCP] Hot reload after merge failed (merge is unaffected; refresh manually): {e}"
            )
            # 失败必须让用户看见：否则只会在之后表现为"调得到工具、但 fetch 查不到服务器"
            try:
                from src.agent.manager import manager

                manager.agent_force_push(
                    "⚠️ 【MCP 热加载失败】合并已完成，但新 MCP 的工具列表刷新失败，"
                    "`Fetch(source='mcp', serve_name=...)` 可能暂时查不到该服务器"
                    "（工具本身仍可正常调用）。\n"
                    f"错误：{e}\n"
                    "可稍后重试（重新刷新 Schema 缓存），或重启应用。",
                    type="system",
                )
            except Exception as notify_err:
                print(
                    f"[Warn][MCP] Failed to send hot reload failure notice: {notify_err}"
                )

    threading.Thread(target=_worker, daemon=True, name="MCP-Merge-HotReload").start()


def _stop_running_mcp(server_name: str, target_dir: str):
    """合并前停止正在运行的 MCP 服务，释放其对本 MCP 目录（尤其 .venv）的文件占用。

    二次合并时，若目标 MCP 仍在内存运行，其 .venv 里的 python.exe/.pyd 会被进程
    锁定，导致 rmtree 删不掉、copytree 报 WinError 183。因此先优雅关闭会话，
    再按命令行强制终止仍占用该目录的残留子进程（如 uv 包装进程）。
    """
    try:
        from src.tool.callmcp.session_manager import ensure_mcp_loop

        loop = ensure_mcp_loop()
        fut = asyncio.run_coroutine_threadsafe(_close_mcp_session(server_name), loop)
        fut.result(timeout=30)
    except Exception as e:
        print(
            f"[Warn][MCP] Graceful shutdown of {server_name} failed; forcing process kill: {e}"
        )

    _kill_processes_by_dir(target_dir)
    time.sleep(0.5)


async def _close_mcp_session(server_name: str):
    from src.tool.callmcp.session_manager import mcp_manager

    ctx = mcp_manager.sessions.get(server_name)
    if ctx is None:
        return
    await mcp_manager._close_session(server_name)
    task = mcp_manager.lifecycle_tasks.get(server_name)
    if task:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=20)
        except Exception:
            pass


def _kill_processes_by_dir(keyword: str):
    """Windows 下按命令行关键字强制终止残留进程树，释放文件锁。"""
    if not sys.platform.startswith("win") or not keyword:
        return

    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        f"Where-Object {{ $_.CommandLine -like '*{keyword}*' }} | "
        "ForEach-Object { $_.ProcessId }"
    )
    try:
        out = (
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=20,
            ).stdout
            or ""
        )
    except Exception:
        return
    for pid in out.split():
        pid = pid.strip()
        if not pid or pid == str(os.getpid()):
            continue
        try:
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
        except Exception:
            pass


def _remove_dir_retry(path: str, attempts: int = 8):
    """删除目录并重试，避免 Windows 文件锁导致残留（不再静默吞错）。"""
    for i in range(attempts):
        try:
            shutil.rmtree(path)
            return
        except OSError:
            if i == attempts - 1:
                raise
            time.sleep(0.75)


MCP_SERVER_CONFIG_FILE = "mcp_config.json"


def _ensure_server_config_template(mcp_dir: str, mcp_name: str):
    """确保沙盒中存在标准配置模板（全新创建时生成，升级时保留原有）。

    结构与市场包一致：`{"mcpServers": {<name>: {command, args, env}}}`。
    """
    config_path = os.path.join(mcp_dir, MCP_SERVER_CONFIG_FILE)
    if os.path.exists(config_path):
        return
    default_config = {
        "mcpServers": {
            mcp_name: {
                "command": "uv",
                "args": ["run", "--directory", ".", "server.py"],
                "env": {},
                "description": "",
            }
        }
    }
    with open(config_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(default_config, f, indent=4, ensure_ascii=False)


def _write_goal_and_guide(workplace_root: str, goal: str):
    """落盘构建目标 GOAL.md，并把开发手册拷进沙盒的 guide/。"""
    write_goal(workplace_root, goal)
    ensure_mcp_guide(workplace_root)


def mcp_improve_init(mcp_name: str, goal: str = "") -> tuple[str, str]:
    """初始化 MCP 进化沙盒，返回 (系统提示, workplace_id)"""
    short_uuid = uuid.uuid4().hex[:5]
    workplace_root = os.path.join(AGENT_VM_DIR, "mcp_workplace", short_uuid)
    workplace_mcp_dir = os.path.join(workplace_root, mcp_name)

    if os.path.exists(workplace_root):
        shutil.rmtree(workplace_root, ignore_errors=True)

    # 1. 创建结构化目录
    os.makedirs(workplace_mcp_dir, exist_ok=True)
    os.makedirs(os.path.join(workplace_mcp_dir, "core"), exist_ok=True)
    os.makedirs(os.path.join(workplace_mcp_dir, "tools"), exist_ok=True)
    os.makedirs(os.path.join(workplace_mcp_dir, "evals"), exist_ok=True)
    os.makedirs(os.path.join(workplace_mcp_dir, "scripts"), exist_ok=True)

    # 2. 固化环境搭建脚本
    # ✅ 骨架对齐 MCP Python SDK v2（协议 2026-07-28）：FastMCP 已更名 MCPServer，
    #    v2 要求 Python 3.11+。
    # ⚠️ 工厂自写工程骨架，不再依赖 `uv init`：uv init 依版本可能额外生成 src 空包和
    #    `[project.scripts]` demo 入口（指向 __init__.py 的 main），导致 pyproject 里的
    #    "入口" 是个打印一行字就退出码 0 的假壳、`uv build` 产出空壳。true 入口统一为 server.py。
    setup_script = f"""#!/bin/bash
# 若工程文件被清空需重建骨架时，保证存在无假入口的 pyproject。
# package=false 禁止把工程作为整包安装，从根源上消除 src 空包与 demo 入口。
# 依赖锁定 SDK v2：MCPServer + 2026-07-28 协议，需要 Python 3.11+。
if [ ! -f pyproject.toml ]; then
  cat > pyproject.toml <<'PYEOF'
[project]
name = "{mcp_name}"
version = "0.1.0"
description = "MCP server: {mcp_name}"
requires-python = ">=3.11"
dependencies = [
    "mcp[cli]>=2",
    "httpx",
]

[tool.uv]
package = false
PYEOF
fi
uv venv --python 3.11 --allow-existing
source .venv/bin/activate
uv add "mcp[cli]>=2" httpx
"""
    with open(
        os.path.join(workplace_mcp_dir, "setup.sh"), "w", encoding="utf-8", newline="\n"
    ) as f:
        f.write(setup_script)

    # ⚠️ 宿主机以 Windows 为主：setup.sh 的 `source .venv/bin/activate` 在 PowerShell 下不可用，
    #    故额外固化为 Windows 准备的等价脚本（UTF-8 无 BOM 写入，避免 TOML 解析失败；
    #    用「行数组」而非 here-string，规避 PS 5.1 对 LF 行尾 here-string 的兼容问题）。
    setup_ps1 = f"""# 若工程文件被清空需重建骨架时，保证存在无假入口的 pyproject。
# package=false 禁止把工程作为整包安装，从根源上消除 src 空包与 demo 入口。
$toml = @(
  '[project]',
  'name = "{mcp_name}"',
  'version = "0.1.0"',
  'description = "MCP server: {mcp_name}"',
  'requires-python = ">=3.11"',
  'dependencies = [',
  '    "mcp[cli]>=2",  # SDK v2：MCPServer + 2026-07-28 协议',
  '    "httpx",',
  ']',
  '',
  '[tool.uv]',
  'package = false'
)
if (-not (Test-Path pyproject.toml)) {{
  [System.IO.File]::WriteAllText(
    (Join-Path $PWD 'pyproject.toml'), ($toml -join \"`r`n\"),
    (New-Object System.Text.UTF8Encoding $false))
}}
uv venv --python 3.11 --allow-existing
. .venv\\Scripts\\Activate.ps1
uv add "mcp[cli]>=2" httpx
"""
    # ⚠️ 必须带 UTF-8 BOM：PowerShell 5.1 对无 BOM 的文件按系统 ANSI 解码，
    #    会把脚本里的中文（注释/字符串）读成乱码并导致解析失败。
    with open(
        os.path.join(workplace_mcp_dir, "setup.ps1"),
        "w",
        encoding="utf-8-sig",
        newline="\n",
    ) as f:
        f.write(setup_ps1)

    # 3. 固化 Core 模块
    with open(os.path.join(workplace_mcp_dir, "core", "__init__.py"), "w") as f:
        f.write("")

    config_py_content = """import logging
import sys

def setup_logging():
    \"\"\"配置日志输出到 stderr，这是保护 STDIO 协议不被破坏的底线\"\"\"
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
"""
    with open(
        os.path.join(workplace_mcp_dir, "core", "config.py"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(config_py_content)

    # 4. 全局实例层 (app.py)
    app_py_content = (
        f"""from mcp.server import MCPServer\n\nmcp = MCPServer("{mcp_name}")\n"""
    )
    with open(
        os.path.join(workplace_mcp_dir, "app.py"), "w", encoding="utf-8", newline="\n"
    ) as f:
        f.write(app_py_content)

    # 5. 固化主入口 (server.py)
    server_py_content = """from app import mcp
from core.config import setup_logging
import tools.sample

def main():
    setup_logging()
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
"""
    with open(
        os.path.join(workplace_mcp_dir, "server.py"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(server_py_content)

    # 6. 固化 Tools 模块
    with open(os.path.join(workplace_mcp_dir, "tools", "__init__.py"), "w") as f:
        f.write("")

    sample_tool_content = """from app import mcp\nimport logging\n\n# ⚠️ 注意：避免工具函数名与你 import 的底层数据处理函数同名！\n# 否则会导致无限递归死循环。\n@mcp.tool()\nasync def sample_tool(param: str) -> str:\n    \"\"\"这是一个示例工具，用于展示标准的注释写法。\n    \n    Args:\n        param: 需要处理的字符串参数，例如用户输入的名字或查询条件。\n    \"\"\"\n    return f"Processed {param}"\n"""
    with open(
        os.path.join(workplace_mcp_dir, "tools", "sample.py"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(sample_tool_content)

    # 7. 生成 evals 测试模板
    evals_template = _skill_template("evals.json").replace("__MCP_NAME__", mcp_name)
    with open(
        os.path.join(workplace_mcp_dir, "evals", "evals.json"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(evals_template)

    # 8. Git 忽略文件
    with open(
        os.path.join(workplace_mcp_dir, ".gitignore"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(".venv/\n__pycache__/\n*.pyc\n")

    # 9. 生成沙盒内部评测脚本
    #    executions 支持断言字段（与宿主机 evaluator.py 配套判分），二者互斥、可选其一：
    #     - expected_output: 稳定不变量用（标记/字段名/错误信息/布尔），校验 str(返回值) 包含该子串。
    #     - not_empty: 易变实时数据用（价格/排名/数量），只断言"返回非空"，避免值漂移导致误红。
    #     - 二者都不写 = 只证明"没抛异常"，不证明结果；期望报错的负例用 expect_error / error_contains。
    #    判定输出统一写入 verdict("pass"/"fail")，宿主机会据此生成绿/红报告。
    evaluation_script = _skill_template("evaluation.py")
    with open(
        os.path.join(workplace_mcp_dir, "scripts", "evaluation.py"),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        f.write(evaluation_script)

    # 10. 生成标准配置模板（合并注册的唯一依据，Agent 须按实际情况维护）
    _ensure_server_config_template(workplace_mcp_dir, mcp_name)

    # 11. 生成构建目标与开发手册
    _write_goal_and_guide(workplace_root, goal)
    return (
        f"【MCP 工厂分配成功】工作区路径：/agent_vm/mcp_workplace/{short_uuid}（workplace_id: {short_uuid}）。\n"
        f"已为你自动搭建了 '{mcp_name}' 环境。"
        f"📘 开发手册：/agent_vm/mcp_workplace/{short_uuid}/guide/SKILL.md"
        f"（先读它，再按索引取 references/ 下对应文档）。"
    ), short_uuid


def mcp_upgrade_init(mcp_name: str, goal: str = "") -> tuple[str, str]:
    """拷贝现存 MCP 至进化沙盒，返回 (系统提示, workplace_id)"""
    target_dir = os.path.join(DATA_ROOT, "mcps", mcp_name)
    if not os.path.exists(target_dir):
        return f"❌ 无法执行升级：未找到名为 '{mcp_name}' 的正式服务。", ""
    short_uuid = uuid.uuid4().hex[:5]
    workplace_root = os.path.join(AGENT_VM_DIR, "mcp_workplace", short_uuid)
    workplace_mcp_dir = os.path.join(workplace_root, mcp_name)
    if os.path.exists(workplace_root):
        shutil.rmtree(workplace_root, ignore_errors=True)
    os.makedirs(workplace_root, exist_ok=True)

    ignore = shutil.ignore_patterns(
        ".venv", "venv", "__pycache__", ".git", "node_modules", ".env", "*.pyc"
    )
    shutil.copytree(target_dir, workplace_mcp_dir, ignore=ignore)
    # 老版本 MCP 没有配置文件，补齐模板（已有则保留 Agent/原版维护的内容）
    _ensure_server_config_template(workplace_mcp_dir, mcp_name)
    _write_goal_and_guide(workplace_root, goal)
    return (
        f"【MCP 升级派发成功】工作区路径：/agent_vm/mcp_workplace/{short_uuid}（workplace_id: {short_uuid}）。\n"
        f"📘 开发手册：/agent_vm/mcp_workplace/{short_uuid}/guide/SKILL.md"
        f"（先读它，再按索引取 references/ 下对应文档）。"
    ), short_uuid


def _merged_server_config(server_conf: dict, target_dir: str) -> dict:
    """把沙盒配置收敛成全局 mcp_config 条目。

    只提取合法键，并保留 Agent 填写的 description；该字段不参与进程启动，
    也不进入配置指纹，因此改描述不会触发 MCP 重启。
    """
    env_data = server_conf.get("env", {})
    if not isinstance(env_data, dict):
        env_data = {}
    command = server_conf.get("command", "uv")
    args = server_conf.get("args", [])
    if not isinstance(args, list):
        args = []

    # STDIO 启动不支持 cwd：相对的 --directory 必须定位到正式目录
    if "--directory" in args:
        idx = args.index("--directory")
        if idx + 1 < len(args) and not os.path.isabs(args[idx + 1]):
            args = list(args)
            args[idx + 1] = target_dir

    payload = {
        "command": command,
        "args": args,
        "env": env_data,
    }
    description = server_conf.get("description", "")
    if isinstance(description, str) and description.strip():
        payload["description"] = description.strip()
    return payload


def mcp_request_handle(workplace_root: str, mcp_name: str, is_approved: bool) -> str:
    """处理 MCP 合并请求的核心逻辑"""
    if not is_approved:
        return f"人类拒绝了 {mcp_name} 的合并请求，已保留当前工作区供调整。"

    source_dir = os.path.join(workplace_root, mcp_name)
    abs_target_dir = os.path.join(DATA_ROOT, "mcps", mcp_name)
    target_dir = abs_target_dir
    is_upgrade = os.path.exists(target_dir)

    # 1. 强校验：读取 Agent 维护的 mcp_config.json（合并注册的唯一依据）
    sandbox_config_path = os.path.join(source_dir, MCP_SERVER_CONFIG_FILE)
    if not os.path.exists(sandbox_config_path):
        return (
            f"❌ 合并失败：沙盒中丢失了必需的配置文件 `{MCP_SERVER_CONFIG_FILE}`，"
            f"请 Agent 重新生成该文件并填写正确配置后再申请合并！"
        )
    try:
        with open(sandbox_config_path, "r", encoding="utf-8") as f:
            sandbox_config = json.load(f)
    except json.JSONDecodeError:
        return (
            f"❌ 合并失败：`{MCP_SERVER_CONFIG_FILE}` JSON 格式损坏，"
            f"请 Agent 修复后再申请合并。"
        )

    # 结构：{"mcpServers": {<name>: {command, args, env}}}，只认当前 MCP 名对应的那一项
    servers = sandbox_config.get("mcpServers")
    server_conf = servers.get(mcp_name) if isinstance(servers, dict) else None
    if not isinstance(server_conf, dict):
        return (
            f"❌ 合并失败：`{MCP_SERVER_CONFIG_FILE}` 中缺少 "
            f"`mcpServers.{mcp_name}` 配置对象，请补齐后再申请合并。"
        )

    # 只提取合法键，过滤掉 Agent 可能乱加的废数据；description 单独保留
    merged_conf = _merged_server_config(server_conf, abs_target_dir)
    env_data = merged_conf["env"]

    # 2. 代码覆盖与拷贝（配置文件为沙盒元数据，不进入正式目录）
    # ① 先停止正在运行的本 MCP 服务，释放对 .venv 等文件的占用，
    #    否则二次合并时 rmtree 删不掉被锁文件，copytree 会报 WinError 183。
    _stop_running_mcp(mcp_name, target_dir)

    # ② 删除旧目录（不静默吞错，确保真正删干净后再拷入）
    if os.path.exists(target_dir):
        _remove_dir_retry(target_dir)
    os.makedirs(os.path.dirname(target_dir), exist_ok=True)

    ignore = shutil.ignore_patterns(
        ".venv",
        "venv",
        "__pycache__",
        ".git",
        "node_modules",
        ".env",
        "*.pyc",
        MCP_SERVER_CONFIG_FILE,
    )
    shutil.copytree(source_dir, target_dir, ignore=ignore)

    # 3. Git 自动接管
    mcps_root = os.path.join(DATA_ROOT, "mcps")
    ensure_git_repo(
        mcps_root, "*.pyc\n__pycache__/\n.venv/\nvenv/\n", capture=True, create=True
    )
    commit_msg = f"{'upgrade' if is_upgrade else 'add'} mcp {mcp_name} {datetime.now().strftime('%Y-%m-%d')}"
    commit_paths(mcps_root, [mcp_name], commit_msg, capture=True)

    # 4. 注入 Agent 声明的配置到 .purrcat/mcp_config.json
    config_path = MCP_CONFIG_PATH
    os.makedirs(os.path.dirname(config_path), exist_ok=True)

    mcp_config = {"mcpServers": {}}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                mcp_config = json.load(f)
        except Exception:
            pass

    if "mcpServers" not in mcp_config:
        mcp_config["mcpServers"] = {}

    mcp_config["mcpServers"][mcp_name] = merged_conf

    with open(config_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(mcp_config, f, indent=2, ensure_ascii=False)

    # 5. 后台热刷新 Schema 缓存与搜索索引：合并即生效，无需重启系统
    _hot_reload_after_merge()

    # 6. 精简干净的返回
    desc_note = "，已同步 description" if merged_conf.get("description") else ""
    return (
        f"🎉 审批通过！MCP '{mcp_name}' 成功合并。\n"
        f"📁 正式路径: {abs_target_dir}\n"
        f"⚙️ 配置已注入全局 `mcp_config.json`（含 {len(env_data)} 个环境变量声明{desc_note}），"
        f"系统正在后台热加载，稍候即可直接调用与搜索。\n"
        f"💡 若 env 中存在留空的密钥，请用户在 `.purrcat/mcp_config.json` 中补齐并保存，"
        f"下次调用会自动以新配置重启该 MCP 子进程，无需重启系统。\n"
        f"Git: {commit_msg}"
    )
