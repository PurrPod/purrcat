"""UI 插件工厂：在 AgentVM 沙盒里生成 web-minimal 插件的文件框架。

与 Skill / MCP / Sensor 工厂不同，UI 插件不需要 UUID 工作区与 Git 流程：
宿主（src/server/api/webmin.py）把 ``AGENT_VM_DIR/ui-plugin/*`` 直接当作一个插件根目录
扫描，所以这里写下的文件就是"已安装的插件"，改完让用户刷新页面即可看到。

开发手册（``skill/``：SKILL.md + references + templates）会整体拷进插件目录的 ``guide/``，
Agent 在沙盒里就地阅读，不进入用户技能目录。
"""

import html
import json
import os
import re
import shutil

from src.evolve.ui_plugin.templates import INDEX_HTML_TPL
from src.utils.config import AGENT_VM_DIR

UI_PLUGIN_DIR = os.path.join(AGENT_VM_DIR, "ui-plugin")

# 开发手册源目录；create/upgrade 时整体拷贝到 <plugin_dir>/guide/
UI_PLUGIN_SKILL_DIR = os.path.join(os.path.dirname(__file__), "skill")
GUIDE_DIR_NAME = "guide"

# 生成时的默认区域：panel 只是"不改就能跑"的保守起点，
# 要入驻其它区域（sidebar / session / pet / popup ...）直接改 plugin.json 的 slot.area 即可。
DEFAULT_AREA = "panel"

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def ensure_ui_plugin_guide(plugin_dir: str) -> str:
    """把开发手册拷进插件目录的 ``guide/``，返回目录路径。

    create/upgrade 都会调用；已存在时整目录覆盖，保证读到的是当前仓库里的版本。
    """
    dest = os.path.join(plugin_dir, GUIDE_DIR_NAME)
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(UI_PLUGIN_SKILL_DIR, dest)
    return dest


def _plugin_json(plugin_id: str, name: str, area: str, goal: str) -> str:
    doc = {
        "id": plugin_id,
        "name": name,
        "description": goal or f"{name}（极简模式 UI 插件）",
        "icon": "panel-left",
        "slot": {"area": area},
        "entry": "index.html",
        "configSchema": [
            {"key": "title", "label": "标题", "type": "text", "default": name},
            {"key": "compact", "label": "紧凑模式", "type": "switch", "default": False},
        ],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def ui_plugin_init(
    target: str, name: str = "", goal: str = ""
) -> tuple[str, str | None]:
    """生成 UI 插件文件框架。

    Args:
        target: 插件 id（目录名，也是 plugin.json 的 id）
        name:   显示名，缺省用插件 id
        goal:   本次开发目标，写进插件描述与返回说明

    Returns:
        (给 Agent 的说明文本, 插件目录绝对路径)；参数非法/目录已存在时目录为 None。
    """
    plugin_id = (target or "").strip()
    if not _ID_RE.match(plugin_id):
        return (
            "❌ 插件 id 非法：只能用小写字母、数字、'-'、'_'，且以字母或数字开头"
            f"（当前为 {target!r}）。换个名字再来。",
            None,
        )

    plugin_name = (name or "").strip() or plugin_id
    plugin_dir = os.path.join(UI_PLUGIN_DIR, plugin_id)
    if os.path.exists(plugin_dir):
        return (
            f"❌ 目标目录已存在：{plugin_dir}\n"
            "同一 id 只能有一份框架；要改代码请直接编辑它，要重建请先删掉整个目录。",
            None,
        )

    os.makedirs(plugin_dir, exist_ok=True)
    with open(os.path.join(plugin_dir, "plugin.json"), "w", encoding="utf-8") as f:
        f.write(_plugin_json(plugin_id, plugin_name, DEFAULT_AREA, goal))
    index_html = (
        INDEX_HTML_TPL.replace("__ID_JSON__", json.dumps(plugin_id))
        .replace("__NAME_JS__", plugin_name.replace("\\", "\\\\").replace("'", "\\'"))
        .replace("__NAME__", html.escape(plugin_name))
        .replace("__ID__", html.escape(plugin_id))
    )
    with open(os.path.join(plugin_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_html)

    guide_dir = ensure_ui_plugin_guide(plugin_dir)
    goal_line = f"本次开发目标：{goal}\n" if goal else ""
    note = (
        f"UI 插件框架已生成：{plugin_dir}\n"
        f"开发手册已拷贝到：{os.path.join(guide_dir, 'SKILL.md')}\n"
        f"先读手册，再按其中的「API 索引」查 references/ 下对应模块，不要一次读完全部文档。\n"
        f"当前区域：{DEFAULT_AREA}（改 plugin.json 的 slot.area 可换区域）\n"
        f"{goal_line}"
    )
    return note, plugin_dir
