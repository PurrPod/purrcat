"""文件工具的共享纯函数。

集中行尾处理、原子写入、统一 diff 与遍历过滤规则，避免 text_ops /
filesystem / history 三处各写一份。
"""

from __future__ import annotations

import difflib
import fnmatch
import os
import tempfile
from functools import lru_cache

from .exceptions import FileSystemError

# search/glob 遍历时跳过的目录（只忽略明确无用的目录，点文件仍可搜索）
IGNORE_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    "__pycache__",
    "venv",
    ".venv",
    "env",
    "dist",
    "build",
    "target",
    ".next",
    "coverage",
    "out",
    "bin",
    "obj",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
}

IGNORE_FILES = {".DS_Store", "Thumbs.db"}

IGNORE_EXTS = (
    ".jpg",
    ".png",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".mp4",
    ".pyc",
    ".exe",
    ".dll",
)


def normalize_newlines(text: str) -> str:
    """归一化行尾为 \\n（匹配与替换统一在 \\n 口径进行）。"""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def detect_dominant_newline(raw: bytes) -> str:
    """检测字节内容的主导行尾：CRLF 占多数则返回 CRLF，否则 LF。"""
    crlf = raw.count(b"\r\n")
    lf = raw.count(b"\n") - crlf
    return "\r\n" if crlf > lf else "\n"


def apply_newline_style(text: str, dominant_nl: str) -> str:
    """按文件原主导行尾写回；LF 保持原样，避免无意义替换。"""
    if dominant_nl != "\n":
        return text.replace("\n", dominant_nl)
    return text


def build_lock_path(target_path: str, lock_dir: str) -> str:
    """生成目标文件独占的锁文件路径（去掉 Windows 盘符冒号）。"""
    safe_lock_name = target_path.replace(os.sep, "%").replace(":", "") + ".lock"
    return os.path.join(lock_dir, safe_lock_name)


def atomic_write_text(target_path: str, text: str) -> None:
    """同目录临时文件 + os.replace 原子覆盖；失败时清理临时文件。"""
    fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(target_path), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(temp_path, target_path)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


def format_diff_path(path_from: str) -> str:
    """展示路径统一带前导 /，确保 diff 头可被 Agent 直接用作 read 路径。"""
    return path_from if path_from.startswith("/") else "/" + path_from


def build_diff(old_text: str, new_text: str, path_from: str) -> str:
    """生成统一 diff 文本（3 行上下文）。"""
    format_path = format_diff_path(path_from)
    diff_lines = difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_text.splitlines(keepends=True),
        fromfile=f"a{format_path}",
        tofile=f"b{format_path}",
        n=3,
    )
    return "".join(diff_lines)


def summarize_diff(diff_text: str) -> str:
    """解析 unified diff，统计新增/删除的代码行数。"""
    if not diff_text:
        return "新增 0 行，删除 0 行"

    additions = 0
    deletions = 0
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1

    return f"新增了 {additions} 行代码，删除了 {deletions} 行代码"


def select_line_window(lines: list[str], offset: int, limit: int) -> tuple[int, int]:
    """把读取窗口夹紧到 [0, total] 区间。"""
    total_lines = len(lines)
    start = max(0, offset)
    end = min(total_lines, start + limit)
    return start, end


def _match_line_numbers(content: str, old_string: str, limit: int = 5) -> list:
    """返回 old_string 命中的行号（去重，最多 limit 个）。"""
    lines = []
    start = 0
    while len(lines) < limit:
        index = content.find(old_string, start)
        if index < 0:
            break
        line_no = content.count("\n", 0, index) + 1
        if line_no not in lines:
            lines.append(line_no)
        start = index + len(old_string)
    return lines


def replace_occurrences(
    content: str, old_string: str, new_string: str, replace_all: bool
) -> tuple[str, int]:
    """执行替换并返回 (新内容, 命中次数)；命中 0 或多次非全量时抛错。"""
    occurrences = content.count(old_string)
    if occurrences == 0:
        raise FileSystemError(
            "Edit 失败: old_string 在文件中未找到。\n"
            "解决：请重新 read 文件确认当前内容，并检查缩进与空白是否一致。"
        )
    if occurrences > 1 and not replace_all:
        line_numbers = _match_line_numbers(content, old_string)
        where = "、".join(f"第 {n} 行" for n in line_numbers)
        raise FileSystemError(
            f"Edit 失败: old_string 出现在 {where}，共 {occurrences} 次，无法精确定位。"
            "请补充上下文后重试。"
        )

    if replace_all:
        return content.replace(old_string, new_string), occurrences
    return content.replace(old_string, new_string, 1), occurrences


def should_skip_dir(name: str) -> bool:
    return name in IGNORE_DIRS


def should_skip_file(name: str) -> bool:
    return name in IGNORE_FILES or name.endswith(IGNORE_EXTS)


def iter_files(root: str, skip_files: bool = True, stats: dict | None = None):
    """遍历目录下的文件，进入子目录前先剪枝。

    使用显式栈而不是 os.walk：被忽略的目录不会被打开和枚举，
    在 node_modules / .venv 这类大目录上能省掉大量 I/O。
    stats 用于累计被跳过的符号链接目录数量。
    """
    if os.path.isfile(root):
        yield root, os.path.basename(root)
        return

    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        # 符号链接目录不跟进，但要让调用方知道跳过了多少
                        if entry.is_symlink() and entry.is_dir():
                            if not should_skip_dir(entry.name) and stats is not None:
                                stats["skipped_symlinks"] = (
                                    stats.get("skipped_symlinks", 0) + 1
                                )
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not should_skip_dir(entry.name):
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=True):
                            if skip_files and should_skip_file(entry.name):
                                continue
                            yield entry.path, os.path.relpath(entry.path, root)
                    except OSError:
                        continue
        except (PermissionError, OSError):
            continue


MAX_BRACE_EXPANSIONS = 64


def _expand_braces(pattern: str) -> list:
    """展开 {a,b} 形式的候选项，最多 64 个；无逗号的 {...} 保持字面量。"""
    start = pattern.find("{")
    if start == -1:
        return [pattern]

    depth = 0
    end = -1
    has_comma = False
    for i in range(start, len(pattern)):
        ch = pattern[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
        elif ch == "," and depth == 1:
            has_comma = True
    if end == -1 or not has_comma:
        return [pattern]

    segments = []
    depth = 1
    last = start + 1
    for i in range(start + 1, end):
        ch = pattern[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 1:
            segments.append(pattern[last:i])
            last = i + 1
    segments.append(pattern[last:end])

    prefix = pattern[:start]
    suffix = pattern[end + 1 :]
    results = []
    for segment in segments:
        for expanded in _expand_braces(prefix + segment + suffix):
            if expanded not in results:
                results.append(expanded)
            if len(results) >= MAX_BRACE_EXPANSIONS:
                return results
    return results


def _match_one(path: str, pattern: str) -> bool:
    if not pattern:
        return False
    path_parts = path.split("/") if path else []
    pat_parts = pattern.split("/")

    @lru_cache(maxsize=None)
    def _match(i: int, j: int) -> bool:
        if j == len(pat_parts):
            return i == len(path_parts)
        if pat_parts[j] == "**":
            # ** 可以消费零个或多个路径段
            return _match(i, j + 1) or (i < len(path_parts) and _match(i + 1, j))
        if i >= len(path_parts):
            return False
        return fnmatch.fnmatchcase(path_parts[i], pat_parts[j]) and _match(i + 1, j + 1)

    return _match(0, 0)


def match_glob(rel_path: str, pattern: str) -> bool:
    """按 / 分段匹配相对路径，** 表示零个或多个路径段。

    不含 / 的 pattern 按文件名匹配任意层级，例如 *.py 能匹配 src/a.py。
    {a,b} 会展开成多个候选 pattern；字面 [ 需写成 [[] 形式（与 ripgrep glob 一致）。
    """
    path = rel_path.replace("\\", "/")
    pat = pattern.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    while pat.startswith("./"):
        pat = pat[2:]
    path = path.strip("/")
    pat = pat.strip("/")
    if not pat:
        return False
    if "/" not in pat:
        return any(
            fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], candidate)
            for candidate in _expand_braces(pat)
        )
    return any(_match_one(path, candidate) for candidate in _expand_braces(pat))
