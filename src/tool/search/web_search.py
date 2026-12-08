"""Web 搜索模块 - Exa 免费远程 MCP 为主，Bing 结果页兜底（与 Fetch 完全解耦）

主路径调用 Exa 的免费 MCP（https://mcp.exa.ai/mcp）的 web_search_exa 工具：
无需 API Key，返回带标题、URL、发布时间、作者与 highlights 的文本结果。
限流、网络不可达或没有有效结果时，回退到原有 Bing 抓取。

Bing 结果质量取决于出口地区：从国内 IP 直连返回"国内版"索引，多实体中文
query 只按首个词召回（「langgraph 和 crewai 区别」只返回 LangGraph）；走境外
出口则返回国际索引。因此两条路径都先直连，失败后再经本机代理重试。
"""

import base64
import json
import os
import re
import socket
import threading
import urllib.parse

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://cn.bing.com/",
}

SEARCH_ENDPOINT = "https://cn.bing.com/search"
HOME_URL = "https://cn.bing.com/"

# Exa 免费 MCP：无需 Key，通过 JSON-RPC 调 web_search_exa
EXA_MCP_URL = "https://mcp.exa.ai/mcp"
EXA_TIMEOUT_SECS = 20
EXA_ERROR_LIMIT = 300
MAX_RESULTS = 20

# 摘要只保留一句左右的篇幅，避免整段正文灌进上下文
SNIPPET_LIMIT = 160
SENTENCE_ENDS = "。！？!?；;\n"

# libcurl 会自己读 HTTP(S)_PROXY/ALL_PROXY，直连必须显式传空值覆盖
DIRECT = {"http": "", "https": ""}

# 本机代理端口：Clash(7897/7890)、v2rayN(10809)
PROXY_PORTS = (7897, 7890, 10809)

# query 词覆盖率低于该阈值时，视为 Bing 头词降级页，改走代理重试
MIN_RELEVANCE = 0.5

# 匹配英文词与中文连续片段。中文无空格，整串匹配几乎必然失配，故按二元组切分；
# 单字和"的/和/与"这类虚词会命中任意标题，会虚高覆盖率，先剔除。
TERM_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*|[\u4e00-\u9fff]+")
STOPWORDS = {"的", "和", "与", "或", "是", "在", "了", "吗", "呢"}

_sessions = {}
_sessions_lock = threading.Lock()
_proxy = ""
_proxy_ready = False


def _detect_proxy() -> str:
    """探测本机代理：显式环境变量 → 系统代理设置 → 常见本机端口。"""
    global _proxy, _proxy_ready
    if _proxy_ready:
        return _proxy

    for key in (
        "PURRCAT_SEARCH_PROXY",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        value = os.environ.get(key)
        if value:
            _proxy = value
            _proxy_ready = True
            return _proxy

    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
        if enabled and server:
            proxy = server.split(";")[0].split("=")[-1]
            _proxy = proxy if "://" in proxy else f"http://{proxy}"
            _proxy_ready = True
            return _proxy
    except Exception:
        pass

    for port in PROXY_PORTS:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.05):
                _proxy = f"http://127.0.0.1:{port}"
                _proxy_ready = True
                return _proxy
        except OSError:
            continue

    _proxy = ""
    _proxy_ready = True
    return _proxy


def _proxies(proxy: str) -> dict:
    return dict(DIRECT) if not proxy else {"http": proxy, "https": proxy}


def _bounded(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _clip_snippet(text: str) -> str:
    """压缩空白并截断摘要，优先在句末断开，避免整段正文进入上下文。"""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= SNIPPET_LIMIT:
        return text
    head = text[:SNIPPET_LIMIT]
    cut = max(head.rfind(ch) for ch in SENTENCE_ENDS)
    if cut >= SNIPPET_LIMIT // 2:
        head = head[: cut + 1]
    else:
        space = head.rfind(" ")
        if space >= SNIPPET_LIMIT // 2:
            head = head[:space]
    return head.rstrip() + "…"


def _build_exa_request(query: str, max_results: int = 5) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "web_search_exa",
            "arguments": {"query": query, "numResults": max_results},
        },
    }


def _parse_exa_sse(body: str) -> str:
    """从 SSE（也接受整体 JSON）中取出第一段 MCP 结果文本。"""
    payloads = [line[6:] for line in body.splitlines() if line.startswith("data: ")]
    if not payloads:
        payloads = [body.strip()]

    for payload in payloads:
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            continue

        rpc_error = data.get("error")
        if rpc_error:
            message = (
                rpc_error.get("message") if isinstance(rpc_error, dict) else rpc_error
            )
            raise RuntimeError(
                _bounded(f"Exa MCP 协议错误: {message}", EXA_ERROR_LIMIT)
            )

        result = data.get("result") or {}
        parts = [
            str(item.get("text") or "")
            for item in result.get("content") or []
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        text = "\n".join(part for part in parts if part.strip()).strip()
        if result.get("isError"):
            raise RuntimeError(
                _bounded(text or "Exa MCP 工具调用失败", EXA_ERROR_LIMIT)
            )
        if text:
            return text

    raise RuntimeError("Exa MCP 未返回内容")


def _parse_exa_text(text: str, max_results: int = 5) -> list:
    """把 Exa 的文本结果拆成 title/url/snippet，过滤非法与重复 URL。"""
    raw = []
    current = None
    highlights = []
    collecting = False

    def flush():
        nonlocal current, highlights, collecting
        if current is not None:
            current["snippet"] = _clip_snippet(" ".join(highlights))
            raw.append(current)
        current, highlights, collecting = None, [], False

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Title: "):
            flush()
            current = {
                "title": stripped[len("Title: ") :].strip(),
                "url": "",
                "snippet": "",
            }
        elif current is None:
            continue
        elif stripped.startswith("URL: "):
            current["url"] = stripped[len("URL: ") :].strip()
        elif stripped.startswith(("Published Date: ", "Published: ", "Author: ")):
            continue
        elif stripped.startswith("Highlights:"):
            collecting = True
        elif collecting and stripped:
            highlights.append(stripped.lstrip("-* ").strip())
    flush()

    results = []
    seen = set()
    for item in raw:
        url = item["url"]
        if not item["title"] or not url.startswith(("http://", "https://")):
            continue
        if url in seen:
            continue
        seen.add(url)
        results.append(item)
        if len(results) >= max_results:
            break
    return results


def _exa_search(query: str, max_results: int = 5) -> tuple:
    body = _build_exa_request(query, max_results)
    headers = {
        "accept": "application/json, text/event-stream",
        "content-type": "application/json",
    }
    proxy = _detect_proxy()
    last_error = ""

    # 先直连，失败后经本机代理重试（Exa 在境外）
    for candidate in ("", proxy) if proxy else ("",):
        try:
            from curl_cffi import requests

            response = requests.post(
                EXA_MCP_URL,
                json=body,
                headers=headers,
                timeout=EXA_TIMEOUT_SECS,
                impersonate="chrome",
                proxies=_proxies(candidate),
            )
        except Exception as e:
            last_error = _bounded(f"Exa MCP 请求失败: {e}", EXA_ERROR_LIMIT)
            continue

        print(
            f"[Debug][Search] Exa MCP HTTP status: {response.status_code}"
            f" (exit={candidate or 'direct'})"
        )
        if response.status_code != 200:
            last_error = f"Exa MCP HTTP {response.status_code}"
            continue

        try:
            results = _parse_exa_text(_parse_exa_sse(response.text), max_results)
        except Exception as e:
            last_error = _bounded(str(e), EXA_ERROR_LIMIT)
            continue

        if results:
            print(f"[Debug][Search] Parsed {len(results)} valid Exa results")
            return results, None
        last_error = "Exa MCP 未返回有效结果"

    return [], last_error or "Exa MCP 请求失败"


def _get_session(proxy: str):
    """按出口复用会话：首次先预热 cn.bing.com，拿到中文市场 cookie。"""
    from curl_cffi import requests

    with _sessions_lock:
        if proxy not in _sessions:
            session = requests.Session()
            try:
                session.get(
                    HOME_URL,
                    headers=DEFAULT_HEADERS,
                    timeout=10,
                    impersonate="chrome",
                    proxies=_proxies(proxy),
                )
            except Exception as e:
                print(f"[Debug][Search] Bing homepage warmup failed: {e}")
            _sessions[proxy] = session
        return _sessions[proxy]


def _build_search_url(query: str) -> str:
    # 与浏览器一致：主机、路径、参数都取最简形式
    return f"{SEARCH_ENDPOINT}?q={urllib.parse.quote(query)}"


def _decode_bing_url(href: str) -> str:
    """还原 bing.com/ck/a 跳转包装里的真实地址；普通链接原样返回。"""
    if "bing.com/ck/a" not in href:
        return href
    try:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        payload = params.get("u", [""])[0]
        if not payload.startswith("a1"):
            return href
        raw = payload[2:]
        raw += "=" * (-len(raw) % 4)
        real = base64.urlsafe_b64decode(raw).decode("utf-8", "ignore")
        return real if real.startswith("http") else href
    except Exception:
        return href


def _parse_bing_html(html: str, max_results: int = 5) -> list:
    """解析 Bing 结果页，返回 title/url/snippet 列表。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    results = []

    for li in soup.find_all("li", class_="b_algo"):
        if len(results) >= max_results:
            break

        h2 = li.find("h2")
        a = h2.find("a") if h2 else None
        if not a or not a.get("href"):
            continue

        link = _decode_bing_url(a["href"])
        if not link.startswith("http"):
            continue

        p = li.find("p")
        results.append(
            {
                "title": a.text,
                "url": link,
                "snippet": _clip_snippet(p.text) if p else "",
            }
        )

    return results


def _query_terms(query: str) -> list:
    terms = []
    for chunk in TERM_RE.findall(query):
        if chunk[0].isascii():
            if len(chunk) >= 2 and chunk.lower() not in STOPWORDS:
                terms.append(chunk.lower())
            continue
        if len(chunk) < 2:
            continue
        if len(chunk) == 2:
            terms.append(chunk)
            continue
        terms.extend(chunk[i : i + 2] for i in range(len(chunk) - 1))
    return terms


def _relevance(results: list, query: str) -> float:
    """结果覆盖了多少 query 词，0~1；用于识别 Bing 的头词降级结果页。"""
    terms = _query_terms(query)
    if not terms:
        return 1.0

    haystack = " ".join(
        f"{item['title']} {item['snippet']} {item['url']}" for item in results
    ).lower()
    return sum(1 for term in terms if term in haystack) / len(terms)


def _fetch_html(url: str, proxy: str) -> str:
    session = _get_session(proxy)
    response = session.get(
        url,
        headers=DEFAULT_HEADERS,
        timeout=10,
        impersonate="chrome",
        proxies=_proxies(proxy),
    )
    print(
        f"[Debug][Search] Bing HTTP status: {response.status_code}"
        f" (exit={proxy or 'direct'})"
    )
    return response.text


def _bing_search(query: str, max_results: int = 5) -> list:
    """伪装版 Bing 爬虫（使用 chrome 指纹绕过 SSL 拦截）"""
    url = _build_search_url(query)
    print(f"[Debug][Search] Requesting Bing search: {url}")

    proxy = _detect_proxy()
    best = []
    best_score = -1.0

    # 先直连；结果只命中首个词时改走本机代理（境外出口的国际索引）
    for candidate in ("", proxy) if proxy else ("",):
        try:
            html = _fetch_html(url, candidate)
        except Exception as e:
            print(f"[Debug][Search] Bing search error: {e}")
            continue

        results = _parse_bing_html(html, max_results)
        score = _relevance(results, query) if results else 0.0
        print(f"[Debug][Search] Parsed {len(results)} valid Bing results")

        if results and score > best_score:
            best, best_score = results, score
        if score >= MIN_RELEVANCE:
            return results

    return best


def web_search(query: str, max_results: int = 5) -> tuple:
    """纯粹的互联网内容检索：Exa 免费 MCP 为主，Bing 兜底。"""
    try:
        max_results = max(1, min(int(max_results or 5), MAX_RESULTS))

        results, exa_error = _exa_search(query, max_results)
        if results:
            return results, None

        print(f"[Debug][Search] Exa MCP unavailable, falling back to Bing: {exa_error}")
        results = _bing_search(query, max_results)
        if results:
            return results, None

        return [], f"搜索未找到相关结果（Exa: {exa_error}；Bing 被拦截或无结果）"

    except Exception as e:
        return [], f"搜索过程异常: {str(e)}"
