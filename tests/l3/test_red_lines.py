"""红线静态检查：把 AGENTS.md 中可自动化的约束变成失败即拦截的用例。"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

ELECTRON_DIR = "electron"
HOST_SRC_DIR = Path("ui") / "web-minimal" / "src" / "host"
PENDING_MARKERS = {"skip", "xfail"}
TASK_ID_RE = re.compile(r"(?:#\d+|[A-Z][A-Z0-9]+-\d+)")
MAX_PENDING_SKIPS = 5


def test_electron_keeps_context_isolation_and_disables_node_integration(repo_root):
    main_js = (repo_root / ELECTRON_DIR / "main.js").read_text(encoding="utf-8")
    preload_js = (repo_root / ELECTRON_DIR / "preload.js").read_text(encoding="utf-8")

    assert not re.search(r"nodeIntegration\s*:\s*true", main_js)
    assert not re.search(r"contextIsolation\s*:\s*false", main_js)
    assert "contextBridge.exposeInMainWorld" in preload_js


def test_electron_windows_use_preload_script(repo_root):
    main_js = (repo_root / ELECTRON_DIR / "main.js").read_text(encoding="utf-8")

    browser_windows = re.findall(r"webPreferences\s*:\s*\{", main_js)
    assert browser_windows, "main.js 中未找到 webPreferences"
    assert main_js.count("preload: path.join(__dirname, 'preload.js')") >= 1


def test_browser_native_views_are_cleaned_up_on_unmount(repo_root):
    """内置浏览器的原生视图不能比插件 iframe 活得更久。

    WebContentsView 是主进程原生图层，iframe 被移除后不会自行消失；
    若只依赖插件自己逐条发 closeTab，快速切面板/关容器时消息一丢，
    网页画面就永久盖在界面上且没有入口关闭。卸载时必须由宿主整批关闭。
    """
    main_js = (repo_root / ELECTRON_DIR / "main.js").read_text(encoding="utf-8")
    host_mount = (repo_root / HOST_SRC_DIR / "mount.ts").read_text(encoding="utf-8")
    plugin_html = (
        repo_root
        / "ui"
        / "web-minimal"
        / "plugins"
        / "builtin"
        / "builtin-browser"
        / "index.html"
    ).read_text(encoding="utf-8")

    assert "browser:close-all" in main_js
    assert "browserCloseAll" in host_mount
    assert "browser.closeAll" in plugin_html


def test_local_file_links_route_to_preview_plugin(repo_root):
    """消息里的文件链接必须交给文件管理插件，而不是留在聊天插件内自我弹窗。"""
    plugin_json = (
        repo_root
        / "ui"
        / "web-minimal"
        / "plugins"
        / "builtin"
        / "builtin-files"
        / "plugin.json"
    ).read_text(encoding="utf-8")
    links_ts = (repo_root / HOST_SRC_DIR / "links.ts").read_text(encoding="utf-8")
    actions_ts = (repo_root / HOST_SRC_DIR / "actions.ts").read_text(encoding="utf-8")
    history_js = (
        repo_root
        / "ui"
        / "web-minimal"
        / "plugins"
        / "builtin"
        / "builtin-history"
        / "history.js"
    ).read_text(encoding="utf-8")

    app_js = (
        repo_root
        / "ui"
        / "web-minimal"
        / "plugins"
        / "builtin"
        / "builtin-files"
        / "app.js"
    ).read_text(encoding="utf-8")
    tree_js = (
        repo_root
        / "ui"
        / "web-minimal"
        / "plugins"
        / "builtin"
        / "builtin-files"
        / "tree.js"
    ).read_text(encoding="utf-8")

    assert '"filePreview": true' in plugin_json
    assert "openFileInPreviewPanel" in links_ts
    assert "takePendingPreviewFile" in links_ts
    assert "takePendingPreviewFolder" in links_ts
    assert "preview.takePendingFile" in actions_ts
    assert "preview.takePendingFolder" in actions_ts
    assert "case 'preview.openFolder':" in actions_ts
    assert "preview.openFile" in history_js
    assert "openPreview(" not in history_js
    # 目录/文件必须由后端 stat 判定（沙盒→宿主机映射），不能靠扩展名猜
    assert "/api/filesystem/stat" in links_ts
    assert "is_dir" in links_ts
    assert "preview.openFolder" in app_js
    assert "openFolder: openFolder" in tree_js


def test_file_manager_drag_to_chat_contract(repo_root):
    """文件行拖到聊天输入框必须用同一自定义 MIME，并由聊天插件转成 file-quote。"""
    plugin_dir = repo_root / "ui" / "web-minimal" / "plugins" / "builtin"
    tree_js = (plugin_dir / "builtin-files" / "tree.js").read_text(encoding="utf-8")
    fm_js = (plugin_dir / "builtin-files" / "fm.js").read_text(encoding="utf-8")
    history_js = (plugin_dir / "builtin-history" / "history.js").read_text(
        encoding="utf-8"
    )

    assert "application/x-purrcat-file" in tree_js
    assert "application/x-purrcat-file" in fm_js
    assert "application/x-purrcat-file" in history_js
    assert "addQuote('file-quote'" in history_js


def test_host_sources_do_not_bypass_typecheck(repo_root):
    offenders = []
    for path in sorted((repo_root / HOST_SRC_DIR).rglob("*.ts")):
        text = path.read_text(encoding="utf-8")
        for directive in ("@ts-ignore", "@ts-nocheck", "@ts-expect-error"):
            if directive in text:
                offenders.append(f"{path.relative_to(repo_root)}: {directive}")

    assert not offenders, "宿主 TS 禁止绕过类型检查：\n" + "\n".join(offenders)


def test_pinned_fixed_slot_fills_its_tiled_window(repo_root):
    """固定位锚点铺满窗口的规则不能只匹配窗口条：pin 后窗口移到 .wm-pin 里。

    锚点失去这条规则会退回 height: auto，iframe 的 100% 高度退化成固有 150px，
    会话位被压成顶部一条、下方留出大面积空白。
    """
    css = (repo_root / "ui" / "web-minimal" / "assets" / "theme.css").read_text(
        encoding="utf-8"
    )
    fillers = [
        selector.strip()
        for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if re.search(r"inset\s*:\s*0", body)
        for selector in head.split(",")
        if '[data-slot="session"]' in selector
    ]

    assert any(".wm-tiles" not in selector for selector in fillers), (
        "固定位锚点铺满窗口的规则只匹配 .wm-tiles，"
        f"Ctrl+←/→ 固定后锚点会掉出规则：{fillers}"
    )


def test_api_docs_match_real_routes(repo_root):
    result = subprocess.run(
        [sys.executable, "scripts/check_api_docs.py"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, (
        f"API 文档与路由不一致，请更新 docs/api：\n{result.stdout}\n{result.stderr}"
    )


def test_agent_entrypoints_do_not_hardcode_secrets(repo_root):
    pattern = re.compile(r"(sk-[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY)")
    offenders = []
    for path in sorted((repo_root / "src").rglob("*.py")):
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(repo_root)))

    assert not offenders, "疑似硬编码密钥：\n" + "\n".join(offenders)


@pytest.mark.parametrize(
    "required_path",
    ["AGENTS.md", "docs/api/README.md", "tests/specs/_TEMPLATE.md"],
)
def test_project_guardrails_exist(repo_root, required_path):
    assert (repo_root / required_path).is_file()


def _pending_skips(repo_root: Path) -> list[tuple[str, int, str, str]]:
    """收集无条件的 skip/xfail；skipif 属于环境分支，不在此列。"""
    rows = []
    for path in sorted((repo_root / "tests").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                continue
            for decorator in node.decorator_list:
                target = (
                    decorator.func if isinstance(decorator, ast.Call) else decorator
                )
                if not isinstance(target, ast.Attribute):
                    continue
                if target.attr not in PENDING_MARKERS:
                    continue
                owner = target.value
                if not (isinstance(owner, ast.Attribute) and owner.attr == "mark"):
                    continue
                reason = ""
                if isinstance(decorator, ast.Call):
                    for keyword in decorator.keywords:
                        if keyword.arg == "reason" and isinstance(
                            keyword.value, ast.Constant
                        ):
                            reason = str(keyword.value.value)
                rows.append(
                    (
                        str(path.relative_to(repo_root)),
                        node.lineno,
                        target.attr,
                        reason,
                    )
                )
    return rows


def test_pending_tests_reference_a_task(repo_root):
    offenders = [
        f"{path}:{line} {mark} reason={reason!r}"
        for path, line, mark, reason in _pending_skips(repo_root)
        if not TASK_ID_RE.search(reason)
    ]

    assert not offenders, (
        "skip/xfail 必须带 reason= 且包含任务编号（如 #123 或 TASK-123）：\n"
        + "\n".join(offenders)
    )


def test_pending_tests_stay_under_budget(repo_root):
    pending = _pending_skips(repo_root)

    assert len(pending) <= MAX_PENDING_SKIPS, (
        f"挂起用例 {len(pending)} 个，超过上限 {MAX_PENDING_SKIPS}；请修复或删除：\n"
        + "\n".join(f"{path}:{line} {mark}" for path, line, mark, _ in pending)
    )
