import os
import codecs
import hashlib
import json

import regex
from filelock import FileLock, Timeout
from src.tool.filesystem import _shared
from src.tool.filesystem.checker import run_code_check, count_code_check_issues
from src.tool.filesystem.exceptions import (
    FileSystemError,
    HostPathNotFoundError,
)
from src.tool.filesystem.utils import require_read, require_write, is_readable
from src.tool.filesystem.history import track_edit, save_backup_meta
from src.utils.config import PURRCAT_DIR, BUFFER_DIR, AGENT_VM_DIR

MAX_LINES_TO_READ = 2000
# 判断文本时只嗅探文件头，避免为识别格式而读入整文件
TEXT_SNIFF_BYTES = 8192
# search 单次正则匹配超时（秒），防止灾难性回溯卡死
SEARCH_REGEX_TIMEOUT = 0.5
# 命中行过长时，只保留命中位置前后各 N 个字符
SEARCH_SNIPPET_CONTEXT = 200
# MarkItDown 转换上限：超过该大小的二进制/富文本不再尝试全量转换
MAX_CONVERT_BYTES = 50 * 1024 * 1024
# 超过该大小的文本不再统计总行数，读到窗口结束即停止
MAX_COUNT_LINES_BYTES = 10 * 1024 * 1024

LOCK_DIR = os.path.join(PURRCAT_DIR, ".agent_locks")
os.makedirs(LOCK_DIR, exist_ok=True)

CACHE_DIR = os.path.join(BUFFER_DIR, "filesystem")
REGISTRY_FILE = os.path.join(CACHE_DIR, "registry.json")

# 代码检查报告落盘目录（放在沙盒 buffer 内，避免污染用户项目）
CHECK_REPORT_DIR = os.path.join(BUFFER_DIR, "filesystem", "lint")


def _save_check_report(target_path: str, report: str) -> str:
    """把完整检查报告写入 buffer 文件，返回 Agent 视角可读的沙盒路径"""
    os.makedirs(CHECK_REPORT_DIR, exist_ok=True)
    path_hash = hashlib.md5(target_path.encode("utf-8")).hexdigest()[:8]
    report_path = os.path.join(
        CHECK_REPORT_DIR, f"{os.path.basename(target_path)}.{path_hash}.lint.txt"
    )
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"# 代码检查报告: {target_path}\n\n{report}\n")

    rel = os.path.relpath(report_path, AGENT_VM_DIR).replace(os.sep, "/")
    return f"/agent_vm/{rel}"


def _get_cache(target_path: str, current_mtime: float):
    """读取缓存文件并验证修改时间是否一致"""
    if not os.path.exists(REGISTRY_FILE):
        return None, False

    try:
        with open(REGISTRY_FILE, "r", encoding="utf-8") as f:
            registry = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None, False

    file_cache = registry.get(target_path)
    if not file_cache:
        return None, False
    # 只缓存 MarkItDown 的转换结果；纯文本走流式窗口读取，不再整文件缓存
    if not file_cache.get("is_converted", False):
        return None, False

    if file_cache.get("mtime") != current_mtime:
        return None, False

    cache_path = file_cache.get("cache_path")
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                return f.readlines(), file_cache.get("is_converted", False)
        except OSError:
            pass

    return None, False


def _set_cache(target_path: str, lines: list, current_mtime: float, is_converted: bool):
    """写入解析结果到缓存文件，并更新注册表"""
    os.makedirs(CACHE_DIR, exist_ok=True)

    path_hash = hashlib.md5(target_path.encode("utf-8")).hexdigest()
    cache_path = os.path.join(CACHE_DIR, f"{path_hash}.cache.txt")

    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            f.writelines(lines)
    except OSError:
        return

    registry_lock = FileLock(REGISTRY_FILE + ".lock", timeout=5)
    try:
        with registry_lock:
            registry = {}
            if os.path.exists(REGISTRY_FILE):
                try:
                    with open(REGISTRY_FILE, "r", encoding="utf-8") as f:
                        registry = json.load(f)
                except (json.JSONDecodeError, OSError):
                    pass

            registry[target_path] = {
                "mtime": current_mtime,
                "cache_path": cache_path,
                "is_converted": is_converted,
            }

            with open(REGISTRY_FILE, "w", encoding="utf-8") as f:
                json.dump(registry, f, ensure_ascii=False, indent=2)
    except Timeout:
        pass


def _looks_like_text(path: str) -> bool:
    """按文件头判断是否为 UTF-8 文本（含 NUL 字节视为二进制）。"""
    with open(path, "rb") as f:
        sample = f.read(TEXT_SNIFF_BYTES)
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _read_text_window(path: str, offset: int, limit: int) -> tuple[list, int, int]:
    """流式读取行窗口：内存只保留窗口内容，同时统计总行数。"""
    start = max(0, offset)
    max_lines = max(0, limit)
    window = []
    total_lines = 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if total_lines >= start and len(window) < max_lines:
                window.append(line)
            total_lines += 1
    if start > total_lines:
        start = total_lines
    return window, start, total_lines


def _read_text_window_partial(
    path: str, offset: int, limit: int
) -> tuple[list, int, bool]:
    """大文件只读到窗口结束：不统计总行数，返回 (窗口, 起始行, 是否还有更多)。"""
    start = max(0, offset)
    max_lines = max(0, limit)
    window = []
    lines_seen = 0
    has_more = False
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if lines_seen < start:
                lines_seen += 1
                continue
            if len(window) < max_lines:
                window.append(line)
                lines_seen += 1
            else:
                has_more = True
                break
    if start > lines_seen:
        start = lines_seen
    return window, start, has_more


def _build_read_result(
    target_path: str,
    window: list,
    start: int,
    total_lines: int | None,
    is_converted: bool,
    has_more: bool | None = None,
) -> dict:
    formatted_lines = [
        f"{start + idx + 1:6d} | {line}" for idx, line in enumerate(window)
    ]
    content = "".join(formatted_lines)
    if window:
        msg = f"读取了 {start + 1} to {start + len(window)} 行"
        if total_lines is None:
            msg += "（大文件，未统计总行数）"
    elif total_lines is None:
        msg = "未读取到内容（大文件，未统计总行数）"
    else:
        msg = f"未读取到内容（文件共 {total_lines} 行）"
    if is_converted:
        msg = "[已自动转为Markdown] " + msg

    if has_more is None and total_lines is not None:
        has_more = start + len(window) < total_lines

    return {
        "path": target_path,
        "is_converted_to_markdown": is_converted,
        "total_lines": total_lines,
        "has_more": bool(has_more),
        "showing_lines": (
            f"{start + 1} to {start + len(window)}" if window else f"{start} to {start}"
        ),
        "content": content if content else "[文件内容为空]",
        "message": msg,
    }


def read_file(path_from: str, offset: int = 0, limit: int = MAX_LINES_TO_READ) -> dict:
    """Read 工具：文本流式窗口读取，富文本/二进制自动转换为 Markdown"""
    target_path = require_read(path_from)

    if not os.path.exists(target_path):
        raise HostPathNotFoundError(target_path)
    if not os.path.isfile(target_path):
        raise FileSystemError(
            f"目标不是一个文件: {target_path}。如果是目录请使用 list。"
        )

    current_mtime = os.path.getmtime(target_path)

    cached_lines, is_converted = _get_cache(target_path, current_mtime)

    if cached_lines is not None:
        total_lines = len(cached_lines)
        start, end = _shared.select_line_window(cached_lines, offset, limit)
        return _build_read_result(
            target_path, cached_lines[start:end], start, total_lines, is_converted
        )

    file_size = os.path.getsize(target_path)

    if _looks_like_text(target_path):
        try:
            if file_size <= MAX_COUNT_LINES_BYTES:
                window, start, total_lines = _read_text_window(
                    target_path, offset, limit
                )
                has_more = None
            else:
                window, start, has_more = _read_text_window_partial(
                    target_path, offset, limit
                )
                total_lines = None
        except UnicodeDecodeError:
            raise FileSystemError(
                f"文件头部像文本，但包含无法按 UTF-8 解码的内容: {target_path}"
            ) from None
        return _build_read_result(
            target_path, window, start, total_lines, False, has_more
        )

    if file_size > MAX_CONVERT_BYTES:
        raise FileSystemError(
            f"文件不是纯文本，且大小 {file_size / 1024 / 1024:.1f}MB 超过转换上限 "
            f"{MAX_CONVERT_BYTES / 1024 / 1024:.0f}MB，无法自动转换为 Markdown: {target_path}"
        )

    try:
        from markitdown import MarkItDown

        md = MarkItDown()
        result = md.convert(target_path)
        if not result.text_content:
            raise FileSystemError("文件转换成功，但提取出的文本内容为空。")
        lines = [line + "\n" for line in result.text_content.split("\n")]

    except ImportError:
        raise FileSystemError(
            "文件似乎是二进制或富文本格式，无法直接读取。\n"
            "提示：宿主机未安装 markitdown"
        )
    except FileSystemError:
        raise
    except Exception as e:
        raise FileSystemError(
            f"文件不是可读文本: {target_path}\n"
            f"既不是有效 UTF-8，MarkItDown 也无法解析: {str(e)}\n"
            "请先用 list/glob 确认文件类型，或只读取文本文件。"
        ) from None

    _set_cache(target_path, lines, current_mtime, True)
    total_lines = len(lines)
    start, end = _shared.select_line_window(lines, offset, limit)
    return _build_read_result(target_path, lines[start:end], start, total_lines, True)


def edit_file(
    path_from: str, old_string: str, new_string: str, replace_all: bool = False
) -> dict:
    """Edit 工具：安全的局部字符串精准替换（支持文件锁和原子写入）"""
    if not old_string:
        raise FileSystemError("old_string 不能为空。")

    target_path = require_write(path_from)
    if not os.path.exists(target_path):
        raise HostPathNotFoundError(target_path)

    lock_path = _shared.build_lock_path(target_path, LOCK_DIR)
    lock = FileLock(lock_path, timeout=15)

    try:
        with lock:
            # 字节级读取：检测原始行尾风格，杜绝 Windows 文本模式把 LF 改写成 CRLF
            with open(target_path, "rb") as f:
                raw_content = f.read()
            dominant_nl = _shared.detect_dominant_newline(raw_content)
            content = _shared.normalize_newlines(raw_content.decode("utf-8"))

            # 匹配口径统一为 \n（read 展示给 Agent 的也是归一化内容）
            old_string = _shared.normalize_newlines(old_string)
            new_string = _shared.normalize_newlines(new_string)

            new_content, occurrences = _shared.replace_occurrences(
                content, old_string, new_string, replace_all
            )

            backup_id = track_edit(target_path)

            # newline="" 禁用平台行尾转换，按文件原主导行尾写回
            _shared.atomic_write_text(
                target_path,
                _shared.apply_newline_style(new_content, dominant_nl),
            )

    except Timeout:
        raise FileSystemError("文件正被其他 Agent 锁定修改，请稍后重试！")

    # 修复点：在 Diff 头中注入完整的相对/沙盒路径，不要用 basename
    diff_text = _shared.build_diff(content, new_content, path_from)
    save_backup_meta(
        target_path, backup_id, diff_text
    )  # 核心：保存 metadata 供全局读取

    check_result = run_code_check(target_path)
    msg = f"成功更新文件 {os.path.basename(target_path)}"
    if check_result:
        report_path = _save_check_report(target_path, check_result)
        issue_count = count_code_check_issues(check_result)
        msg += (
            f"\n\n代码检查到 {issue_count} 条问题，"
            f"完整 lint 报告见（可自行 read 查看）：{report_path}"
        )

    return {
        "path": target_path,
        "backup_id": backup_id,
        "message": msg,
        "replaced_occurrences": occurrences if replace_all else 1,
        "diff": diff_text,  # 修改为 diff_text
    }


def write_file(path_from: str, content: str) -> dict:
    """Write 工具：全量覆盖写入或创建新文件（支持文件锁和原子写入），带完整 Diff"""
    if content is None:
        raise FileSystemError("写入内容(content)不能为空。")

    target_path = require_write(path_from)
    os.makedirs(os.path.dirname(target_path), exist_ok=True)

    lock_path = _shared.build_lock_path(target_path, LOCK_DIR)
    lock = FileLock(lock_path, timeout=15)

    try:
        with lock:
            # 1. 在覆盖前，先字节级读取旧文件（如存在）：检测行尾风格供写回适配
            old_content = ""
            dominant_nl = "\n"
            if os.path.exists(target_path):
                with open(target_path, "rb") as f:
                    old_raw = f.read()
                dominant_nl = _shared.detect_dominant_newline(old_raw)
                old_content = _shared.normalize_newlines(old_raw.decode("utf-8"))

            backup_id = track_edit(target_path)

            # 归一化后按旧文件主导行尾适配（新文件保持 LF），杜绝平台行尾转换
            norm_content = _shared.normalize_newlines(content)
            _shared.atomic_write_text(
                target_path,
                _shared.apply_newline_style(norm_content, dominant_nl),
            )

    except Timeout:
        raise FileSystemError("文件正被其他 Agent 锁定修改，请稍后重试！")

    # 2. 使用 difflib 计算全量覆盖的真实 Diff
    diff_text = _shared.build_diff(old_content, norm_content, path_from)
    save_backup_meta(
        target_path, backup_id, diff_text
    )  # 核心：保存 metadata 供全局读取

    msg = f"成功写入文件 {os.path.basename(target_path)} (长度: {len(content)})"

    return {
        "path": target_path,
        "backup_id": backup_id,
        "message": msg,
        "diff": diff_text,  # 修改为 diff_text
    }


def _search_encodings(path: str) -> tuple:
    """按 BOM/内容嗅探可尝试的编码；二进制文件返回空。"""
    with open(path, "rb") as f:
        head = f.read(TEXT_SNIFF_BYTES)
    if head.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return ("utf-32",)
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return ("utf-16",)
    if head.startswith(codecs.BOM_UTF8):
        return ("utf-8-sig",)
    if b"\x00" in head:
        return ()
    return ("utf-8", "gb18030")


def _match_snippet(line: str, match) -> str:
    """命中行过长时只截取命中位置附近的片段。"""
    text = line.rstrip("\r\n")
    if len(text) <= SEARCH_SNIPPET_CONTEXT * 2 + 100:
        return text.strip()
    start = max(0, match.start() - SEARCH_SNIPPET_CONTEXT)
    end = min(len(text), match.end() + SEARCH_SNIPPET_CONTEXT)
    snippet = text[start:end].strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(text):
        snippet += "..."
    return snippet


def _search_file_matches(path: str, compiled, limit: int) -> tuple:
    """搜索单个文件，返回 (命中列表, 是否超时, 是否为二进制)。

    编码按 UTF-8、GB18030 依次尝试；某轮解码失败时丢弃该轮已收集的行，
    避免把半截乱码结果混进最终输出。
    """
    try:
        encodings = _search_encodings(path)
    except OSError:
        return [], False, False
    if not encodings:
        return [], False, True

    for encoding in encodings:
        file_matches = []
        try:
            with open(path, "r", encoding=encoding) as f:
                for i, line in enumerate(f):
                    try:
                        match = compiled.search(line, timeout=SEARCH_REGEX_TIMEOUT)
                    except TimeoutError:
                        return file_matches, True, False
                    if match:
                        file_matches.append((i + 1, _match_snippet(line, match)))
                        if len(file_matches) >= limit:
                            return file_matches, False, False
            return file_matches, False, False
        except UnicodeDecodeError:
            continue
        except (PermissionError, OSError):
            return [], False, False
    return [], False, False


def search_file(path_from: str, pattern: str, glob: str | None = None) -> dict:
    """Grep 工具：安全的正则全局搜索，支持目录或单个文件，可按 glob 过滤路径"""
    search_dir = require_read(path_from)
    if not os.path.exists(search_dir):
        raise FileSystemError(f"Grep 搜索路径无效: {search_dir}")
    if not os.path.isdir(search_dir) and not os.path.isfile(search_dir):
        raise FileSystemError(f"Grep 搜索路径无效: {search_dir}")

    try:
        compiled = regex.compile(pattern)
    except regex.error as e:
        raise FileSystemError(f"正则表达式无效: {e}")

    glob = (glob or "").strip() or None
    matches = []
    truncated = False
    timed_out = False
    skipped_binary = 0
    stats = {"skipped_symlinks": 0}
    MAX_MATCHES = 50

    for file_path, rel_path in _shared.iter_files(search_dir, stats=stats):
        rel_path = rel_path.replace("\\", "/")
        if glob and not _shared.match_glob(rel_path, glob):
            continue
        if not is_readable(file_path):
            continue

        remaining = MAX_MATCHES - len(matches)
        file_matches, file_timed_out, file_binary = _search_file_matches(
            file_path, compiled, remaining + 1
        )
        if file_binary:
            skipped_binary += 1
            continue
        matches.extend(
            f"{rel_path}:{line_no}:{snippet}"
            for line_no, snippet in file_matches[:remaining]
        )
        if len(file_matches) > remaining:
            truncated = True
            break
        if file_timed_out:
            timed_out = True
            break

    results = "\n".join(matches) if matches else "未找到匹配项"
    if truncated:
        results += (
            "\n... [已达到 50 条上限，结果已截断。"
            "建议缩小 path，或提供更精确的 glob 以获取更多结果]"
        )
    if timed_out:
        results += (
            "\n... [正则匹配超时，结果可能不完整。建议缩小 path，或使用更精确的 glob]"
        )
    if skipped_binary:
        if os.path.isfile(search_dir) and skipped_binary == 1:
            results += "\n... [该文件为二进制，已跳过搜索]"
        else:
            results += f"\n... [已跳过 {skipped_binary} 个二进制文件]"
    if stats["skipped_symlinks"]:
        results += f"\n... [已跳过 {stats['skipped_symlinks']} 个符号链接目录]"

    return {
        "search_dir": search_dir,
        "pattern": pattern,
        "glob": glob,
        "match_count": len(matches),
        "truncated": truncated,
        "timed_out": timed_out,
        "skipped_binary": skipped_binary,
        "skipped_symlinks": stats["skipped_symlinks"],
        "results": results,
    }


def glob_file(path_from: str, pattern: str) -> dict:
    """Glob 工具：按模式匹配并按时间排序"""
    search_dir = require_read(path_from)
    if not os.path.exists(search_dir):
        raise FileSystemError(f"Glob 搜索路径无效: {search_dir}")
    if not os.path.isdir(search_dir) and not os.path.isfile(search_dir):
        raise FileSystemError(f"Glob 搜索路径无效: {search_dir}")
    if pattern.rstrip().endswith(("/", "\\")):
        raise FileSystemError("glob 只匹配文件，目录请使用 list")

    matched_paths = []
    stats = {"skipped_symlinks": 0}
    for file_path, rel_path in _shared.iter_files(
        search_dir, skip_files=False, stats=stats
    ):
        rel_path = rel_path.replace("\\", "/")
        if not _shared.match_glob(rel_path, pattern):
            continue
        try:
            if is_readable(file_path) and os.path.isfile(file_path):
                matched_paths.append((file_path, rel_path))
        except OSError:
            continue

    def safe_getmtime(item):
        try:
            return os.path.getmtime(item[0])
        except OSError:
            return 0

    matched_paths.sort(key=safe_getmtime, reverse=True)
    truncated = len(matched_paths) > 100
    results = [rel_path for _, rel_path in matched_paths[:100]]
    notes = []
    if truncated:
        notes.append(
            f"共找到 {len(matched_paths)} 个文件，仅显示前 100 个。"
            "建议缩小 path 或使用更精确的 pattern。"
        )
    if stats["skipped_symlinks"]:
        notes.append(f"已跳过 {stats['skipped_symlinks']} 个符号链接目录")
    message = " ".join(notes)

    return {
        "search_dir": search_dir,
        "pattern": pattern,
        "total_matches": len(matched_paths),
        "truncated": truncated,
        "skipped_symlinks": stats["skipped_symlinks"],
        "message": message,
        "files_sorted_by_mtime": results,
    }
