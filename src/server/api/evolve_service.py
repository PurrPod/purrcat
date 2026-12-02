"""进化工厂服务层：沙盒扫描、文件读写、评测启动/报告读取与 Git 回滚。

路由层（evolve.py）只保留 Pydantic 模型与薄委托；本模块保留原有
HTTPException 语义与返回结构。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import traceback
from datetime import datetime
from typing import Optional

import yaml
from fastapi import HTTPException

from src.evolve import (
    agentloop_factory_init,
    agentloop_request_handle,
    graph_factory_init,
    graph_request_handle,
    mcp_improve_init,
    mcp_request_handle,
    mcp_upgrade_init,
    record_trace_meta,
    run_mcp_eval_background,
    run_sensor_eval_background,
    run_skill_eval_background,
    sensor_factory_init,
    sensor_request_handle,
    skill_improve_init,
    skill_request_handle,
)
from src.utils.config import (
    AGENT_VM_DIR,
    GRAPHS_DIR,
    PARADIGMS_DIR,
    SENSOR_EXTENSION_DIR,
    SKILL_DIR,
)


def get_root(module_type: str) -> str:
    return os.path.join(AGENT_VM_DIR, f"{module_type}_workplace")


def body_root(module_type: str, workplace_id: str, name: str) -> str:
    """沙盒内「本体」所在目录。

    skill/mcp/sensor/graph 的本体是 workplace 下的同名子目录；agentloop 的本体是
    workplace 根目录下的单个 <name>.yaml，故直接返回工作区根。
    """
    if module_type == "agentloop":
        return os.path.join(get_root(module_type), workplace_id)
    return os.path.join(get_root(module_type), workplace_id, name)


def resolve_workplace_dir(module_type: str, workplace_id: str) -> str:
    """沙盒工作区目录（供「查看文件」在系统文件管理器中打开）。"""
    if (
        not module_type
        or not workplace_id
        or "/" in workplace_id
        or "\\" in workplace_id
    ):
        raise HTTPException(status_code=400, detail="非法的沙盒标识")
    return os.path.join(get_root(module_type), workplace_id)


def _open_in_file_manager(path: str) -> None:
    """用系统文件管理器打开目录（Windows / macOS / Linux）。"""
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal_workplace(module_type: str, workplace_id: str) -> dict:
    """在系统文件管理器中打开沙盒工作区目录。"""
    path = resolve_workplace_dir(module_type, workplace_id)
    if not os.path.isdir(path):
        raise HTTPException(status_code=404, detail="沙盒工作区不存在")
    try:
        _open_in_file_manager(path)
    except Exception as e:  # noqa: BLE001 - 交由上层返回可读错误
        raise HTTPException(status_code=500, detail=f"无法打开文件管理器：{e}")
    return {"ok": True, "path": path}


# ==========================================
# 🔧 通用 Git 操作辅助函数
# ==========================================
def unified_generate_diff(name: str, workplace_root: str, module_type: str) -> str:
    if module_type == "sensor":
        # sensor 插件包是 <name>/ 文件夹：正式库 <name>.py ↔ 沙盒 <name>/<name>.py
        source_dir = os.path.join(SENSOR_EXTENSION_DIR, f"{name}.py")
        target_dir = os.path.join(workplace_root, name, f"{name}.py")
        label = "Sensor"
    elif module_type == "agentloop":
        # agentloop 本体是单文件：正式库 paradigms/<name>.yaml ↔ 沙盒 <name>.yaml
        source_dir = os.path.join(PARADIGMS_DIR, f"{name}.yaml")
        target_dir = os.path.join(workplace_root, f"{name}.yaml")
        label = "AgentLoop"
    elif module_type == "graph":
        # graph 本体是文件夹：正式库 graph/<name> ↔ 沙盒 <name>
        source_dir = os.path.join(GRAPHS_DIR, name)
        target_dir = os.path.join(workplace_root, name)
        label = "Graph"
    elif module_type == "mcp":
        source_dir = f"./mcps/{name}"
        target_dir = os.path.join(workplace_root, name)
        label = "MCP"
    else:
        source_dir = os.path.join(SKILL_DIR, name)
        target_dir = os.path.join(workplace_root, name)
        label = "Skill"

    if not os.path.exists(source_dir):
        return f"这是一个全新的 {label}：{name}，无历史版本（全部为新增）。"

    try:
        result = subprocess.run(
            ["git", "diff", "--no-index", source_dir, target_dir],
            capture_output=True,
            text=True,
        )
        diff_output = result.stdout
        if not diff_output.strip():
            return "文件内容与主库相比没有任何改变。"
        return diff_output
    except Exception as e:
        return f"差异对比生成失败: {str(e)}"


def unified_rollback(name: str, module_type: str) -> str:
    if module_type == "sensor":
        repo_root = SENSOR_EXTENSION_DIR
        target = f"{name}.py"
    elif module_type == "agentloop":
        repo_root = PARADIGMS_DIR
        target = f"{name}.yaml"
    elif module_type == "graph":
        repo_root = GRAPHS_DIR
        target = name
    else:
        repo_root = "./mcps" if module_type == "mcp" else SKILL_DIR
        target = name
    git_dir = os.path.join(repo_root, ".git")

    if not os.path.exists(git_dir):
        return "回滚失败：没有找到 Git 仓库，无法追溯历史。"

    try:
        log_check = subprocess.run(
            ["git", "log", "--oneline", "--", target],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        if not log_check.stdout.strip():
            return f"回滚失败：未找到 '{name}' 的任何 Git 提交历史。"

        subprocess.run(
            ["git", "checkout", "HEAD~1", "--", target],
            cwd=repo_root,
            check=True,
            capture_output=True,
        )

        current_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        commit_msg = (
            f"rollback {module_type} {name} to previous state at {current_date}"
        )

        subprocess.run(["git", "commit", "-m", commit_msg], cwd=repo_root, check=True)
        return f"回滚成功！'{name}' 已恢复至上一个版本，并生成了 Rollback Commit。"

    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode("utf-8") if e.stderr else str(e)
        return f"回滚执行异常：{stderr}"


# ==========================================
# 🚀 编排入口（供路由薄委托）
# ==========================================
_GOAL_HEADER_LINES = {"🎯 Build Goal", "Build Goal"}
_MCP_CONFIG_FILES = ("mcp_config.json", "mcp_server_config.json")


def _mcp_config_path(mcp_dir: str) -> str:
    """MCP 配置文件名：新版 mcp_config.json，旧沙盒为 mcp_server_config.json。"""
    for fname in _MCP_CONFIG_FILES:
        path = os.path.join(mcp_dir, fname)
        if os.path.isfile(path):
            return path
    return ""


def _mcp_server_conf(config: dict, name: str) -> dict:
    """兼容新版 mcpServers.<name> 与旧版根级 command/args 两种结构。"""
    if not isinstance(config, dict):
        return {}
    servers = config.get("mcpServers")
    if isinstance(servers, dict):
        conf = servers.get(name)
        if isinstance(conf, dict):
            return conf
        for value in servers.values():
            if isinstance(value, dict):
                return value
        return {}
    return config


def _is_mcp_body(path: str) -> bool:
    """判断目录是否为 MCP 本体（排除 guide/ 与 iteration-* 等辅助目录）。"""
    if _mcp_config_path(path):
        return True
    return os.path.isfile(os.path.join(path, "app.py")) and os.path.isfile(
        os.path.join(path, "server.py")
    )


def _read_goal_line(workplace_dir: str) -> str:
    """取 GOAL.md 的第一行有效文本（跳过模板标题），作为沙盒缺省说明。"""
    try:
        with open(os.path.join(workplace_dir, "GOAL.md"), "r", encoding="utf-8") as f:
            text = f.read(4096)
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line and line not in _GOAL_HEADER_LINES:
            return line[:200]
    return ""


def _workplace_description(module_type: str, workplace_dir: str, name: str) -> str:
    """从沙盒本体读取一行 description；skill 回落 trace_to_skill.json，其他回落 GOAL.md。"""
    try:
        if module_type == "skill":
            from pathlib import Path

            from src.utils.skill_helper import _parse_skill_md

            skill_md = os.path.join(workplace_dir, name, "SKILL.md")
            if os.path.isfile(skill_md):
                meta = _parse_skill_md(Path(skill_md)).get("metadata", {})
                desc = str(meta.get("description") or meta.get("desc") or "").strip()
                # 骨架里的占位说明不算描述；带引号的 frontmatter 值去掉外层引号
                if len(desc) >= 2 and desc[0] == desc[-1] and desc[0] in "\"'":
                    desc = desc[1:-1].strip()
                if desc and not desc.startswith("请在此处填写"):
                    return desc
        elif module_type == "graph":
            graph_file = os.path.join(workplace_dir, name, "graph.json")
            if os.path.isfile(graph_file):
                with open(graph_file, "r", encoding="utf-8") as f:
                    desc = (json.load(f) or {}).get("description") or ""
                if desc:
                    return str(desc).strip()
        elif module_type == "mcp":
            config_path = _mcp_config_path(os.path.join(workplace_dir, name))
            if config_path:
                with open(config_path, "r", encoding="utf-8") as f:
                    conf = _mcp_server_conf(json.load(f), name)
                desc = conf.get("description") or ""
                if desc:
                    return str(desc).strip()
        elif module_type == "agentloop":
            for item in sorted(os.listdir(workplace_dir)):
                if not item.endswith((".yaml", ".yml")):
                    continue
                path = os.path.join(workplace_dir, item)
                if not os.path.isfile(path):
                    continue
                with open(path, "r", encoding="utf-8") as f:
                    desc = (yaml.safe_load(f) or {}).get("description") or ""
                if desc:
                    return str(desc).strip()
                break
    except Exception:  # noqa: BLE001 - 描述缺失不应影响沙盒列表
        pass
    if module_type == "skill":
        from src.evolve.skill.trace import read_goal

        goal = read_goal(workplace_dir)
        if goal:
            return goal
    return _read_goal_line(workplace_dir)


def scan_workplaces(module_type: str) -> list:
    """扫描指定加工厂的沙盒列表。"""
    workplaces = []
    root = get_root(module_type)
    if os.path.exists(root):
        for wid in os.listdir(root):
            w_path = os.path.join(root, wid)
            if not os.path.isdir(w_path):
                continue

            if module_type == "sensor":
                # sensor 工厂：插件包是工作区下的 <name>/ 文件夹（内含 <name>/<name>.py）
                item_name = "unknown"
                for item in sorted(os.listdir(w_path)):
                    plugin_dir = os.path.join(w_path, item)
                    if os.path.isdir(plugin_dir) and os.path.isfile(
                        os.path.join(plugin_dir, f"{item}.py")
                    ):
                        item_name = item
                        break
                if item_name != "unknown":
                    workplaces.append(
                        {
                            "workplace_id": wid,
                            "name": item_name,
                            "status": "processing",
                            "description": _workplace_description(
                                module_type, w_path, item_name
                            ),
                        }
                    )
                continue

            if module_type == "agentloop":
                # agentloop 工厂：本体是工作区根目录下的单个 <name>.yaml（不是同名子目录）
                item_name = "unknown"
                for item in sorted(os.listdir(w_path)):
                    if item.endswith((".yaml", ".yml")) and os.path.isfile(
                        os.path.join(w_path, item)
                    ):
                        item_name = os.path.splitext(item)[0]
                        break
                if item_name != "unknown":
                    workplaces.append(
                        {
                            "workplace_id": wid,
                            "name": item_name,
                            "status": "processing",
                            "description": _workplace_description(
                                module_type, w_path, item_name
                            ),
                        }
                    )
                continue

            item_name = "unknown"
            for item in sorted(os.listdir(w_path)):
                item_path = os.path.join(w_path, item)
                if not os.path.isdir(item_path) or item.startswith(
                    ("iteration-", "trigger-")
                ):
                    continue
                # skill 工厂：技能本体是含 SKILL.md 的目录（跳过 blind-* 等评估产物目录）
                if module_type == "skill" and not os.path.exists(
                    os.path.join(item_path, "SKILL.md")
                ):
                    continue
                # graph 工厂：图本体是含 graph.json 的目录
                if module_type == "graph" and not os.path.exists(
                    os.path.join(item_path, "graph.json")
                ):
                    continue
                # mcp 工厂：服务器本体是含配置文件（或 app.py + server.py）的目录
                if module_type == "mcp" and not _is_mcp_body(item_path):
                    continue
                item_name = item
                break
            if item_name != "unknown":
                workplaces.append(
                    {
                        "workplace_id": wid,
                        "name": item_name,
                        "status": "processing",
                        "description": _workplace_description(
                            module_type, w_path, item_name
                        ),
                    }
                )
    return workplaces


def init_sandbox(
    module_type: str,
    name: str,
    is_upgrade: bool,
    goal: str,
    trace: bool,
    session_id: str,
) -> dict:
    try:
        if module_type == "mcp":
            msg, workplace_id = (
                mcp_upgrade_init(name, goal)
                if is_upgrade
                else mcp_improve_init(name, goal)
            )
        elif module_type == "sensor":
            msg, workplace_id = sensor_factory_init(name, is_upgrade, goal)
        elif module_type == "agentloop":
            msg, workplace_id = agentloop_factory_init(name, is_upgrade, goal)
        elif module_type == "graph":
            msg, workplace_id = graph_factory_init(name, is_upgrade, goal)
        else:
            msg, workplace_id = skill_improve_init(name, is_upgrade, goal)

        if not workplace_id:
            raise HTTPException(status_code=400, detail=msg)

        # trace2skill：记录来源会话 Token 快照，与构建目标一起写入 evals/trace_to_skill.json
        # （快照失败不阻断建厂）
        if trace and session_id and module_type == "skill":
            record_trace_meta(workplace_id, session_id)

        return {"status": "success", "workplace_id": workplace_id, "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"初始化沙盒失败: {str(e)}")


def read_sandbox_files(
    module_type: str, workplace_id: str, name: str, filename: str
) -> dict:
    base_path = body_root(module_type, workplace_id, name)
    if not os.path.exists(base_path):
        raise HTTPException(status_code=404, detail="沙盒工作区不存在")

    if not filename:
        files_list = []
        hidden_dirs = {"__pycache__", ".venv", "node_modules"}
        if module_type == "skill":
            hidden_dirs.add("iterations")
        for root_dir, dirs, files in os.walk(base_path):
            # 评估产物目录（iteration-* / trigger-*）与依赖目录不进文件树
            dirs[:] = [
                d
                for d in dirs
                if d not in hidden_dirs and not d.startswith(("iteration-", "trigger-"))
            ]
            for file in files:
                if file.endswith((".pyc", ".png", ".jpg")):
                    continue
                rel_path = os.path.relpath(os.path.join(root_dir, file), base_path)
                files_list.append(rel_path)
        return {"content": "", "attachments": sorted(files_list)}

    file_path = os.path.join(base_path, filename)
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return {"content": f.read()}
    raise HTTPException(status_code=404, detail="文件不存在")


def write_sandbox_file(
    module_type: str, workplace_id: str, name: str, filename: str, content: str
) -> dict:
    try:
        file_path = os.path.join(body_root(module_type, workplace_id, name), filename)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
        return {"status": "success", "message": "保存成功"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"保存文件失败: {str(e)}")


def read_sandbox_paradigm(workplace_id: str, name: str) -> dict:
    """读取沙盒内 AgentLoop 范式（YAML）并解析为结构化对象（供面板编辑器加载）。"""
    path = os.path.join(get_root("agentloop"), workplace_id, f"{name}.yaml")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="范式的沙盒文件不存在")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"YAML 解析失败: {e}")
    return {"name": name, "data": data if isinstance(data, dict) else {}}


def save_sandbox_paradigm(workplace_id: str, name: str, data: dict) -> dict:
    """把结构化对象序列化回沙盒内 <name>.yaml（面板编辑器的「保存到沙盒」）。"""
    path = os.path.join(get_root("agentloop"), workplace_id, f"{name}.yaml")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump(
                data if isinstance(data, dict) else {},
                f,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
            )
    except yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"YAML 序列化失败: {e}")
    return {"status": "success", "message": "保存成功"}


def run_evals(module_type: str, workplace_id: str, name: str, session_id: str) -> dict:
    try:
        if module_type == "mcp":
            run_mcp_eval_background(workplace_id, name, session_id)
        elif module_type == "sensor":
            run_sensor_eval_background(workplace_id, name)
        else:
            run_skill_eval_background(
                workplace_id, name, session_id, new_iteration=True
            )
        return {"status": "success", "message": "测试流水线已启动"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"启动测试失败: {str(e)}")


def list_iterations(module_type: str, workplace_id: str) -> list:
    w_path = _iterations_base(module_type, workplace_id)
    iters = []
    if w_path and os.path.exists(w_path):
        for item in os.listdir(w_path):
            match = re.match(r"iteration-(\d+)", item)
            if match:
                iters.append(int(match.group(1)))
    return sorted(iters)


def _iterations_base(module_type: str, workplace_id: str) -> str:
    """返回某轮评测的迭代目录父级。

    skill 的迭代放在技能目录的 evals/iterations/ 下；其他工厂仍放在工作区根目录。
    """
    if module_type == "skill":
        w_path = os.path.join(get_root("skill"), workplace_id)
        if os.path.isdir(w_path):
            for item in sorted(os.listdir(w_path)):
                candidate = os.path.join(w_path, item)
                if os.path.isdir(candidate) and os.path.isfile(
                    os.path.join(candidate, "SKILL.md")
                ):
                    return os.path.join(candidate, "evals", "iterations")
        return ""
    return os.path.join(get_root(module_type), workplace_id)


def _latest_iteration(module_type: str, workplace_id: str) -> Optional[int]:
    iters = list_iterations(module_type, workplace_id)
    return max(iters) if iters else None


def read_eval_report(
    module_type: str, workplace_id: str, iteration: Optional[int]
) -> dict:
    """读取某轮评测结果。

    skill 返回 l0/l1/l3，mcp 返回 l0/l1/l2 结构化 JSON；其他类型仍返回 report.html。
    """
    if module_type in ("skill", "mcp"):
        stage_ids = ("l0", "l1", "l3") if module_type == "skill" else ("l0", "l1", "l2")
        base = _iterations_base(module_type, workplace_id)
        if not base:
            return {"report_html": "", "stages": {}, "trace": {}}
        if iteration is None:
            iteration = _latest_iteration(module_type, workplace_id)
        if iteration is None:
            return {"report_html": "", "stages": {}, "trace": {}}
        iteration_dir = os.path.join(base, f"iteration-{iteration}")
        stages = {}
        for stage in stage_ids:
            path = os.path.join(iteration_dir, f"{stage}.json")
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        stages[stage] = json.load(f)
                except (OSError, json.JSONDecodeError):
                    stages[stage] = None
            else:
                stages[stage] = None
        trace_meta = {}
        if module_type == "skill":
            # trace2skill 来源会话快照，用于报告里的 token 节省对比
            trace_path = os.path.join(
                os.path.dirname(os.path.dirname(base)), "evals", "trace_to_skill.json"
            )
            if os.path.exists(trace_path):
                try:
                    with open(trace_path, "r", encoding="utf-8") as f:
                        trace_meta = json.load(f)
                except (OSError, json.JSONDecodeError):
                    trace_meta = {}
        # 尚未迁移的历史迭代只有 report.html：阶段全空时回退到旧报告
        report_html = ""
        if not any(stages.values()):
            legacy_path = os.path.join(iteration_dir, "report.html")
            if os.path.exists(legacy_path):
                try:
                    with open(legacy_path, "r", encoding="utf-8") as f:
                        report_html = f.read()
                except OSError:
                    report_html = ""
        return {"report_html": report_html, "stages": stages, "trace": trace_meta}

    w_path = os.path.join(get_root(module_type), workplace_id)
    if iteration is None:
        iteration = _latest_iteration(module_type, workplace_id)

    if iteration is not None:
        report_path = os.path.join(w_path, f"iteration-{iteration}", "report.html")
        if os.path.exists(report_path):
            with open(report_path, "r", encoding="utf-8") as f:
                return {"report_html": f.read()}
    return {"report_html": ""}


def read_benchmark(
    module_type: str, workplace_id: str, iteration: Optional[int]
) -> dict:
    """读取某轮体检的结构化结论（benchmark.json），供前端展示逐条判据与未覆盖项。"""
    w_path = os.path.join(get_root(module_type), workplace_id)
    if iteration is None:
        iteration = _latest_iteration(module_type, workplace_id)
    if iteration is None:
        return {"benchmark": None}

    bench_path = os.path.join(w_path, f"iteration-{iteration}", "benchmark.json")
    if not os.path.exists(bench_path):
        return {"benchmark": None}
    try:
        with open(bench_path, "r", encoding="utf-8") as f:
            return {"benchmark": json.load(f)}
    except (json.JSONDecodeError, OSError):
        return {"benchmark": None}


def build_diff(module_type: str, workplace_id: str, name: str) -> dict:
    try:
        w_path = os.path.join(get_root(module_type), workplace_id)
        return {"diff_content": unified_generate_diff(name, w_path, module_type)}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"生成 Diff 失败: {str(e)}")


def handle_request(
    module_type: str,
    workplace_id: str,
    name: str,
    is_approved: bool,
    reject_reason: Optional[str],
) -> dict:
    try:
        w_path = os.path.join(get_root(module_type), workplace_id)
        if not is_approved:
            reason_path = os.path.join(
                body_root(module_type, workplace_id, name), "REJECT_REASON.md"
            )
            with open(reason_path, "w", encoding="utf-8") as f:
                f.write(
                    f"# Human Code Review Feedback\n\n你的 Pull Request 被人类拒绝。"
                    f"请阅读以下修复建议并重新修改代码：\n\n{reject_reason}"
                )
            return {
                "status": "rejected",
                "message": "已将拒绝意见抛回沙盒，Agent可读取并继续调整。",
            }

        if module_type == "mcp":
            msg = mcp_request_handle(w_path, name, is_approved)
        elif module_type == "sensor":
            msg = sensor_request_handle(w_path, name, is_approved)
        elif module_type == "agentloop":
            msg = agentloop_request_handle(w_path, name, is_approved)
        elif module_type == "graph":
            msg = graph_request_handle(w_path, name, is_approved)
        else:
            msg = skill_request_handle(w_path, name, is_approved)
        return {"status": "success", "message": msg}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"处理合并请求失败: {str(e)}")


def rollback(module_type: str, name: str) -> dict:
    try:
        msg = unified_rollback(name, module_type)
        if "失败" in msg or "异常" in msg:
            raise HTTPException(status_code=400, detail=msg)
        return {"status": "success", "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"强制回滚失败: {str(e)}")


def delete_workplace(workplace_id: str, module_type: str) -> dict:
    """前端手动彻底删除工厂沙盒。"""
    try:
        w_path = os.path.join(get_root(module_type), workplace_id)
        if not os.path.exists(w_path):
            raise HTTPException(status_code=404, detail="沙盒不存在或已被删除")

        def on_rm_error(func, path, exc_info):
            try:
                os.chmod(path, stat.S_IWRITE)
                func(path)
            except Exception:
                pass

        shutil.rmtree(w_path, onerror=on_rm_error)
        return {"status": "success", "message": "沙盒已彻底清理"}

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"沙盒删除失败: {str(e)}")
