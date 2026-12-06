"""文件工具纯函数边界（SPEC-016 AC-7）。"""

from __future__ import annotations

import os
import time

import pytest

from src.tool.filesystem import _shared
from src.tool.filesystem import text_ops
from src.tool.filesystem.exceptions import FileSystemError


def test_normalize_newlines_collapses_crlf_and_cr():
    """SPEC-016 AC-7：匹配与替换统一在 \\n 口径。"""
    assert _shared.normalize_newlines("a\r\nb\rc\n") == "a\nb\nc\n"


def test_detect_dominant_newline():
    """SPEC-016 AC-7：主导行尾为 CRLF 时写回 CRLF，否则 LF。"""
    assert _shared.detect_dominant_newline(b"a\r\nb\r\nc\n") == "\r\n"
    assert _shared.detect_dominant_newline(b"a\nb\nc\r\n") == "\n"
    assert _shared.detect_dominant_newline(b"") == "\n"


def test_apply_newline_style_only_rewrites_lf():
    """SPEC-016 AC-7：仅当主导行尾不是 LF 时替换，避免二次污染。"""
    assert _shared.apply_newline_style("a\nb", "\n") == "a\nb"
    assert _shared.apply_newline_style("a\nb", "\r\n") == "a\r\nb"


def test_build_lock_path_is_stable_and_collision_free(tmp_path):
    """SPEC-016 AC-7：同一路径生成同一锁文件，不同路径不冲突。"""
    lock_dir = str(tmp_path)
    first = _shared.build_lock_path(os.path.join("a", "b.txt"), lock_dir)
    second = _shared.build_lock_path(os.path.join("a", "b.txt"), lock_dir)
    other = _shared.build_lock_path(os.path.join("a", "c.txt"), lock_dir)

    assert first == second
    assert first != other
    assert first.endswith(".lock")
    assert ":" not in os.path.basename(first)


def test_atomic_write_text_replaces_content_without_temp_leftovers(tmp_path):
    """SPEC-016 AC-7：原子写入覆盖旧内容并清理临时文件。"""
    target = tmp_path / "note.txt"
    target.write_text("old", encoding="utf-8")

    _shared.atomic_write_text(str(target), "new\r\nline")

    assert target.read_bytes() == b"new\r\nline"
    assert [p.name for p in tmp_path.iterdir()] == ["note.txt"]


def test_build_diff_uses_sandbox_style_path(tmp_path):
    """SPEC-016 AC-7：diff 头使用以 / 开头的展示路径，而非 basename。"""
    diff = _shared.build_diff("old\n", "new\n", "agent_vm/a.txt")

    assert "--- a/agent_vm/a.txt" in diff
    assert "+++ b/agent_vm/a.txt" in diff
    assert "-old" in diff
    assert "+new" in diff


def test_search_file_accepts_single_file(tmp_path, monkeypatch):
    """search 既可以收目录，也可以直接收一个文件。"""
    target = tmp_path / "memo.json"
    target.write_text("alpha\nbeta\n", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.search_file(str(target), "alpha")

    assert result["match_count"] == 1
    assert result["results"] == "memo.json:1:alpha"


def test_filesystem_returns_error_instead_of_raising(monkeypatch):
    """预期内的文件错误应回给 Agent，而不是冒泡成系统异常。"""
    from src.tool.filesystem.filesystem import FileSystem
    from src.tool.filesystem.exceptions import FileSystemError

    def fake_read(*_args, **_kwargs):
        raise FileSystemError("文件不是可读文本")

    monkeypatch.setattr("src.tool.filesystem.filesystem.read_file", fake_read)

    result = FileSystem("read", path="ignored")

    assert "文件不是可读文本" in result["content"]
    assert result["metadata"]["type"] == "error"


def test_summarize_diff_counts_added_and_removed_lines():
    """SPEC-016 AC-7：diff 摘要只统计内容行，不统计文件头。"""
    diff = "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n+more\n"

    assert _shared.summarize_diff(diff) == "新增了 2 行代码，删除了 1 行代码"
    assert _shared.summarize_diff("") == "新增 0 行，删除 0 行"


def test_select_line_window_clamps_bounds():
    """SPEC-016 AC-7：读取窗口起点不为负，终点不超过总行数。"""
    lines = ["0\n", "1\n", "2\n"]

    assert _shared.select_line_window(lines, -5, 2) == (0, 2)
    assert _shared.select_line_window(lines, 2, 99) == (2, 3)
    assert _shared.select_line_window([], 0, 10) == (0, 0)


def test_replace_occurrences_rejects_missing_and_ambiguous():
    """SPEC-016 AC-7：找不到或多次命中时保持原有报错语义。"""
    with pytest.raises(FileSystemError, match="未找到"):
        _shared.replace_occurrences("abc", "x", "y", replace_all=False)

    with pytest.raises(FileSystemError, match="第 1 行.*第 3 行"):
        _shared.replace_occurrences("a\nx\na", "a", "b", replace_all=False)

    with pytest.raises(FileSystemError, match="第 1 行.*共 2 次"):
        _shared.replace_occurrences("a a", "a", "b", replace_all=False)


def test_replace_occurrences_replace_all_and_single():
    """SPEC-016 AC-7：replace_all 与首个命中替换的返回值一致。"""
    assert _shared.replace_occurrences("a a", "a", "b", replace_all=True) == (
        "b b",
        2,
    )
    assert _shared.replace_occurrences("x a y", "a", "b", replace_all=False) == (
        "x b y",
        1,
    )


def test_read_file_streams_window_and_reports_total_lines(tmp_path, monkeypatch):
    """read 只保留窗口内容，但总行数仍准确。"""
    target = tmp_path / "big.log"
    target.write_text("".join(f"line{i}\n" for i in range(1, 10001)), encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.read_file(str(target), offset=4999, limit=2)

    assert result["total_lines"] == 10000
    assert "5000 | line5000" in result["content"]
    assert "5001 | line5001" in result["content"]
    assert "line4999" not in result["content"]


def test_read_file_rejects_binary_over_conversion_limit(tmp_path, monkeypatch):
    """二进制文件超过转换上限时直接报错，不进入 MarkItDown。"""
    target = tmp_path / "big.bin"
    target.write_bytes(b"\x00" * 16)
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))
    monkeypatch.setattr(text_ops, "MAX_CONVERT_BYTES", 8)

    with pytest.raises(FileSystemError, match="超过转换上限"):
        text_ops.read_file(str(target))


def test_large_text_skips_total_lines_and_stops_at_window(tmp_path, monkeypatch):
    """大文件不统计总行数，只读到窗口结束并返回 has_more。"""
    target = tmp_path / "huge.log"
    target.write_text("a\nb\nc\n", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))
    monkeypatch.setattr(text_ops, "MAX_COUNT_LINES_BYTES", 4)

    first = text_ops.read_file(str(target), offset=0, limit=2)

    assert first["total_lines"] is None
    assert first["has_more"] is True
    assert "1 | a" in first["content"]
    assert "2 | b" in first["content"]
    assert "c" not in first["content"]
    assert "未统计总行数" in first["message"]

    last = text_ops.read_file(str(target), offset=2, limit=2)

    assert last["total_lines"] is None
    assert last["has_more"] is False
    assert "3 | c" in last["content"]


def test_read_image_inline_uses_session_attachment(monkeypatch, tmp_path):
    """支持视觉时，read 图片走 vision 直注并带上会话 ID。"""
    from src.tool.filesystem import filesystem

    target = tmp_path / "shot.png"
    target.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    monkeypatch.setattr(filesystem, "require_read", lambda _path: str(target))
    calls = {}

    def fake_inline(paths, session_id=None):
        calls["paths"] = paths
        calls["session_id"] = session_id
        return {
            "content": [{"type": "text", "text": "[图片 1.png]", "image_ref": "x"}],
            "metadata": {"type": "text"},
        }

    monkeypatch.setattr("src.tool.task.vision.vision_inline", fake_inline)

    result = filesystem._read_image(
        str(target), {"_vision_mode": True, "_session_id": "s1"}
    )

    assert calls == {"paths": [str(target)], "session_id": "s1"}
    assert result["content"][0]["image_ref"] == "x"


def test_read_image_without_vision_uses_advisor(monkeypatch, tmp_path):
    """不支持视觉时，read 图片交给视觉顾问分析。"""
    from src.tool.filesystem import filesystem

    target = tmp_path / "shot.png"
    target.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    monkeypatch.setattr(filesystem, "require_read", lambda _path: str(target))

    def fake_vision(paths, prompt):
        assert paths == [str(target)]
        assert prompt == filesystem.DEFAULT_IMAGE_PROMPT
        return {"analysis_result": "这是一张界面截图"}

    monkeypatch.setattr("src.tool.task.vision.vision", fake_vision)

    result = filesystem._read_image(str(target), {"_vision_mode": False})

    assert "这是一张界面截图" in result["content"]


def test_read_image_advisor_uses_content_as_prompt(monkeypatch, tmp_path):
    """read 图片走视觉顾问时，content 作为顾问提示词。"""
    from src.tool.filesystem import filesystem

    target = tmp_path / "shot.png"
    target.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    monkeypatch.setattr(filesystem, "require_read", lambda _path: str(target))
    calls = {}

    def fake_vision(paths, prompt):
        calls["paths"] = paths
        calls["prompt"] = prompt
        return {"analysis_result": "按钮有错位"}

    monkeypatch.setattr("src.tool.task.vision.vision", fake_vision)

    result = filesystem._read_image(
        str(target), {"_vision_mode": False, "content": "只看按钮是否错位"}
    )

    assert calls == {"paths": [str(target)], "prompt": "只看按钮是否错位"}
    assert "按钮有错位" in result["content"]


def test_match_glob_supports_double_star_and_basename():
    """glob：** 跨层级，不含 / 时按文件名匹配任意层级。"""
    assert _shared.match_glob("src/a.py", "**/*.py")
    assert _shared.match_glob("src/deep/a.py", "src/**/*.py")
    assert _shared.match_glob("src/a.py", "src/**/*.py")
    assert _shared.match_glob("a.py", "*.py")
    assert _shared.match_glob("src/a.py", "*.py")
    assert _shared.match_glob("src/a.py", "./src/*.py")
    assert _shared.match_glob("./src/a.py", "./src/**/*.py")
    assert not _shared.match_glob("src/a.ts", "*.py")
    assert not _shared.match_glob("tests/a.py", "src/**/*.py")


def test_match_glob_expands_braces_and_literal_brackets():
    """glob 支持 {a,b} 展开，字面 [ 用 [[] 表示。"""
    assert _shared.match_glob("src/a.py", "{src,utils}/*.py")
    assert _shared.match_glob("utils/a.py", "{src,utils}/*.py")
    assert not _shared.match_glob("other/a.py", "{src,utils}/*.py")
    assert _shared.match_glob("a/b/c.ts", "**/*.{py,ts}")
    assert _shared.match_glob("lib/deep/c.py", "{src,{lib,utils}}/**/*.py")
    assert _shared.match_glob("brackets[1]/a.txt", "brackets[[]1]/*.txt")
    assert not _shared.match_glob("brackets1/a.txt", "brackets[[]1]/*.txt")
    # 无逗号的花括号保持字面量
    assert _shared.match_glob("literal{x}/a.py", "literal{x}/*.py")


def test_search_glob_filters_and_prunes_ignored_dirs(tmp_path, monkeypatch):
    """search 的 glob 只过滤路径，遍历会跳过 node_modules 但保留 .github。"""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("needle\n", encoding="utf-8")
    (tmp_path / "src" / "a.ts").write_text("needle\n", encoding="utf-8")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "ci.yml").write_text("needle\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("needle\n", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    filtered = text_ops.search_file(str(tmp_path), "needle", glob="**/*.py")
    assert filtered["match_count"] == 1
    assert "src/a.py" in filtered["results"]
    assert "a.ts" not in filtered["results"]

    all_hits = text_ops.search_file(str(tmp_path), "needle")
    assert all_hits["match_count"] == 3
    assert ".github/ci.yml" in all_hits["results"]
    assert "node_modules" not in all_hits["results"]


def test_search_includes_dotfiles_but_skips_binary_exts(tmp_path, monkeypatch):
    """点文件可搜索，二进制扩展名仍跳过。"""
    (tmp_path / ".gitignore").write_text("needle\n", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"needle")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    result = text_ops.search_file(str(tmp_path), "needle")

    assert ".gitignore" in result["results"]
    assert "image.png" not in result["results"]


def test_search_truncation_message_and_count(tmp_path, monkeypatch):
    """截断提示不再计入 match_count，并提示缩小范围。"""
    target = tmp_path / "many.txt"
    target.write_text("".join(f"needle {i}\n" for i in range(60)), encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.search_file(str(target), "needle")

    assert result["match_count"] == 50
    assert result["truncated"] is True
    assert "已达到 50 条上限" in result["results"]
    assert "51" not in result["results"]


def test_glob_prunes_ignored_dirs_and_matches_double_star(tmp_path, monkeypatch):
    """glob 会剪枝 node_modules，保留 .github，并按 ** 语义匹配。"""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "deep").mkdir()
    (tmp_path / "src" / "a.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "deep" / "b.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "a.ts").write_text("", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.py").write_text("", encoding="utf-8")
    for ignored in (".next", "coverage", "out", "bin", "obj"):
        (tmp_path / ignored).mkdir()
        (tmp_path / ignored / "probe.py").write_text("", encoding="utf-8")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "ci.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    nested = text_ops.glob_file(str(tmp_path), "**/*.py")
    assert set(nested["files_sorted_by_mtime"]) == {
        "src/a.py",
        "src/deep/b.py",
        ".github/ci.py",
    }
    assert nested["truncated"] is False

    direct = text_ops.glob_file(str(tmp_path), "src/*.py")
    assert direct["files_sorted_by_mtime"] == ["src/a.py"]

    dotted = text_ops.glob_file(str(tmp_path), "./src/*.py")
    assert dotted["files_sorted_by_mtime"] == ["src/a.py"]


def test_glob_reports_truncation(tmp_path, monkeypatch):
    """glob 超过 100 条时给出截断提示。"""
    for i in range(105):
        (tmp_path / f"f{i:03}.txt").write_text("", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    result = text_ops.glob_file(str(tmp_path), "*.txt")

    assert result["total_matches"] == 105
    assert len(result["files_sorted_by_mtime"]) == 100
    assert result["truncated"] is True
    assert "仅显示前 100 个" in result["message"]


def test_search_falls_back_to_gbk(tmp_path, monkeypatch):
    """UTF-8 解码失败时回退到 GB18030，兼容 GBK 文件。"""
    target = tmp_path / "gbk.txt"
    target.write_bytes("这是GBK编码的中文 TODO行\n".encode("gbk"))
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.search_file(str(target), "TODO")

    assert result["match_count"] == 1
    assert "TODO" in result["results"]


def test_search_clips_long_matched_line(tmp_path, monkeypatch):
    """超长命中行只返回命中位置附近的片段，避免撑爆输出。"""
    target = tmp_path / "longline.txt"
    target.write_text("A" * 500_000 + "NEEDLE" + "B" * 500_000 + "\n", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.search_file(str(target), "NEEDLE")

    assert result["match_count"] == 1
    assert "NEEDLE" in result["results"]
    assert len(result["results"]) < 2000
    assert "..." in result["results"]


def test_search_times_out_on_catastrophic_regex(tmp_path, monkeypatch):
    """灾难性回溯会被单次匹配超时截断，而不是卡死整个搜索。"""
    target = tmp_path / "redos.txt"
    target.write_text("A" * 50_000 + "\n", encoding="utf-8")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))
    monkeypatch.setattr(text_ops, "SEARCH_REGEX_TIMEOUT", 0.01)

    started = time.monotonic()
    result = text_ops.search_file(str(target), "(A+)+X")
    elapsed = time.monotonic() - started

    assert result["timed_out"] is True
    assert elapsed < 2


def test_search_reports_explicit_binary_file(tmp_path, monkeypatch):
    """显式搜索二进制文件时明确提示跳过，而不是误报未找到。"""
    target = tmp_path / "exactbin.dat"
    target.write_bytes(b"needle\x00data")
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(target))

    result = text_ops.search_file(str(target), "needle")

    assert result["match_count"] == 0
    assert result["skipped_binary"] == 1
    assert "该文件为二进制，已跳过搜索" in result["results"]


def test_glob_rejects_directory_pattern(tmp_path, monkeypatch):
    """尾斜杠表示目录意图时明确拒绝，不要静默当成文件模式。"""
    (tmp_path / "src").mkdir()
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    with pytest.raises(FileSystemError, match="目录请使用 list"):
        text_ops.glob_file(str(tmp_path), "src/*/")


def test_iter_files_counts_skipped_symlink_dirs(tmp_path, monkeypatch):
    """符号链接目录不跟进，但会计入 skipped_symlinks。"""

    class FakeEntry:
        name = "loop"
        path = str(tmp_path / "loop")

        def is_symlink(self):
            return True

        def is_dir(self, follow_symlinks=True):
            return True

        def is_file(self, follow_symlinks=True):
            return False

    class FakeScandir:
        def __init__(self, entries):
            self.entries = entries

        def __enter__(self):
            return self.entries

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(_shared.os, "scandir", lambda _path: FakeScandir([FakeEntry()]))
    stats = {"skipped_symlinks": 0}

    assert list(_shared.iter_files(str(tmp_path), stats=stats)) == []
    assert stats["skipped_symlinks"] == 1


def test_glob_reports_skipped_symlink_dirs(tmp_path, monkeypatch):
    """glob 结果中说明跳过了几个符号链接目录。"""
    (tmp_path / "a.py").write_text("", encoding="utf-8")
    original = _shared.iter_files

    def fake_iter_files(root, skip_files=True, stats=None):
        if stats is not None:
            stats["skipped_symlinks"] = 1
        yield from original(root, skip_files=skip_files)

    monkeypatch.setattr(_shared, "iter_files", fake_iter_files)
    monkeypatch.setattr(text_ops, "require_read", lambda _path: str(tmp_path))

    result = text_ops.glob_file(str(tmp_path), "**/*.py")

    assert result["skipped_symlinks"] == 1
    assert "已跳过 1 个符号链接目录" in result["message"]
