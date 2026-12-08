"""Fetch 内容处理：编码、HTML→文本与原始内容裁剪（SPEC-022 AC-2）。"""

from __future__ import annotations

from src.tool.fetch import _shared
from src.tool.fetch.web_content_fetch import (
    _fast_fetch_raw_text,
    _fetch_html_http,
    _render_via_host,
)


def test_detect_charset_reads_header_and_falls_back():
    """SPEC-022 AC-2：从 Content-Type 解析 charset，缺失时回落默认值。"""
    assert _shared.detect_charset("text/html; charset=UTF-8") == "UTF-8"
    assert _shared.detect_charset("text/html; charset=gbk") == "gbk"
    # 带引号的 charset 不在原实现识别范围内，保持回落到默认值
    assert _shared.detect_charset('application/json; charset="gbk"') == "utf-8"
    assert _shared.detect_charset("text/html") == "utf-8"
    assert _shared.detect_charset(None, default="gbk") == "gbk"


def test_decode_bytes_uses_charset_and_falls_back_to_utf8():
    """SPEC-022 AC-2：未知编码不抛异常，按 UTF-8 替换解码。"""
    assert _shared.decode_bytes("中文".encode("gbk"), "gbk") == "中文"
    assert _shared.decode_bytes("中文".encode("utf-8"), "utf-8") == "中文"
    assert _shared.decode_bytes(b"\xff", "no-such-charset") == "\ufffd"


def test_clip_bytes_truncates_to_limit():
    """SPEC-022 AC-2：响应体按字节上限裁剪。"""
    assert _shared.clip_bytes(b"abcdef", 3) == b"abc"
    assert _shared.clip_bytes(b"abc", 10) == b"abc"
    assert _shared.clip_bytes(b"", 10) == b""


def test_looks_like_raw_text_url_matches_hosts_and_suffixes():
    """SPEC-022 AC-2：原始文本地址按域名与后缀快速识别。"""
    assert _shared.looks_like_raw_text_url("https://raw.githubusercontent.com/a/b.py")
    assert _shared.looks_like_raw_text_url("https://example.com/data.json?download=1")
    assert not _shared.looks_like_raw_text_url("https://example.com/article")


def test_build_raw_text_result_markdown_is_returned_verbatim():
    """SPEC-022 AC-2：Markdown 原始内容不加代码围栏。"""
    result = _shared.build_raw_text_result(
        "https://example.com/readme.md", "# 标题", "text/markdown"
    )

    assert result == {
        "url": "https://example.com/readme.md",
        "title": "raw: readme.md",
        "content": "# 标题",
        "content_type": "markdown",
    }


def test_build_raw_text_result_uses_fenced_language_and_title_suffix():
    """SPEC-022 AC-2：代码类后缀加语言围栏，标题附带内容类型。"""
    py = _shared.build_raw_text_result(
        "https://example.com/main.py", "print(1)", "text/plain; charset=utf-8"
    )
    assert py["content"] == "```python\nprint(1)\n```"
    assert py["title"] == "raw: main.py (text/plain)"

    plain = _shared.build_raw_text_result("https://example.com/blob", "abc", "")
    assert plain["content"] == "```\nabc\n```"
    assert plain["content_type"] == "text"


def test_binary_rejection_blocks_non_text_mime():
    """非文本 MIME 直接拒绝，文本类型放行。"""
    assert _shared.binary_rejection("image/png") is not None
    assert _shared.binary_rejection("application/pdf") is not None
    assert _shared.binary_rejection("text/html; charset=utf-8") is None
    assert _shared.binary_rejection("application/json") is None


def test_binary_rejection_sniffs_missing_mime_and_octet_stream():
    """缺失 MIME 与 octet-stream 交给字节嗅探，不能把二进制当文本。"""
    png = b"\x89PNG\r\n\x1a\n" + bytes(range(256))

    assert _shared.binary_rejection(None, png) is not None
    assert _shared.binary_rejection("application/octet-stream", png) is not None
    assert _shared.binary_rejection("application/octet-stream", b"plain text") is None


def test_fetch_html_http_rejects_binary_response(monkeypatch):
    """HTML 抓取路径遇到图片 MIME 时返回错误而不是乱码正文。"""

    class FakeResponse:
        status_code = 200
        headers = {"Content-Type": "image/png"}
        content = b"\x89PNG\r\n\x1a\n" + bytes(range(64))

        def close(self):
            pass

    monkeypatch.setattr(
        "curl_cffi.requests.get", lambda *args, **kwargs: FakeResponse()
    )

    result, error = _fetch_html_http("https://example.com/chart.png")

    assert result is None
    assert "image/png" in error


def test_fetch_html_http_rejects_binary_without_mime(monkeypatch):
    """缺少 Content-Type 时也要靠字节嗅探拦住二进制。"""

    class FakeResponse:
        status_code = 200
        headers = {}
        content = b"\x89PNG\r\n\x1a\n" + bytes(range(64))

        def close(self):
            pass

    monkeypatch.setattr(
        "curl_cffi.requests.get", lambda *args, **kwargs: FakeResponse()
    )

    result, error = _fetch_html_http("https://example.com/chart")

    assert result is None
    assert "二进制" in error


def test_fast_fetch_raw_text_rejects_binary(monkeypatch):
    """raw 文本快通道也不能把二进制地址当文本解码。"""

    class FakeHeaders(dict):
        def get_content_charset(self):
            return "utf-8"

    class FakeResponse:
        headers = FakeHeaders({"Content-Type": "image/png"})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return b"\x89PNG\r\n\x1a\n" + bytes(range(64))

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *args, **kwargs: FakeResponse()
    )

    result, error = _fast_fetch_raw_text(
        "https://raw.githubusercontent.com/example/chart.png"
    )

    assert result is None
    assert "image/png" in error


def test_render_via_host_bypasses_env_proxy(monkeypatch, tmp_path):
    """宿主控制口在回环地址，不能被 HTTP(S)_PROXY 转发出去。"""
    import importlib
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    module = importlib.import_module("src.tool.fetch.web_content_fetch")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = b'{"ok":true,"html":"<html><body><p>ok</p></body></html>"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        state_file = tmp_path / "control.json"
        state_file.write_text(
            json.dumps({"port": server.server_port, "token": "test"}), encoding="utf-8"
        )
        monkeypatch.setattr(module, "_CONTROL_STATE_FILE", str(state_file))
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)

        html = _render_via_host("https://example.com/page")

        assert html is not None
        assert "<p>ok</p>" in html
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_html_to_markdown_prefers_main_and_strips_noise():
    """SPEC-022 AC-2：优先 main/article，去掉导航与页脚。"""
    html = (
        "<html><head><title>示例</title></head><body>"
        "<nav>菜单</nav><main><h1>标题</h1><p>正文内容</p></main>"
        "<footer>页脚</footer></body></html>"
    )

    title, text = _shared.html_to_markdown(html, "https://example.com")

    assert title == "示例"
    assert "标题" in text and "正文内容" in text
    assert "菜单" not in text and "页脚" not in text


def test_html_to_markdown_falls_back_to_paragraphs_when_too_short():
    """SPEC-022 AC-2：正文过短时退化为段落汇总，仍保留有效文本。"""
    html = "<html><body><div>第一段</div><div>第二段</div></body></html>"

    title, text = _shared.html_to_markdown(html, "https://example.com/no-title")

    assert title == "https://example.com/no-title"
    assert "第一段" in text and "第二段" in text
