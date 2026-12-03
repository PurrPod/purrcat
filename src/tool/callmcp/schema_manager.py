"""MCP Schema 管理，负责拉取并缓存 MCP 服务器的 Schema"""

import asyncio
import json
import os
import threading
from typing import Dict, List

from src.tool.callmcp.session_manager import _run_sync, load_configs, mcp_manager
from src.utils.config import MCP_SCHEMA_CACHE_FILE

# 修复全局锁，保护 Schema 文件的并发读写
SCHEMA_LOCK = threading.Lock()

# 刷新中标记拉取 Schema 需要逐个 server 冷启动握手（合并 MCP 后可能耗时数十秒），
# 期间缓存文件还是上一代内容；标记出来是为了让 fetch 提示"稍候重试"，
# 而不是把旧列表当成权威结论、误报"找不到服务器"。
_REFRESHING = threading.Event()
_REFRESH_START_LOCK = threading.Lock()


def is_refreshing() -> bool:
    """Schema 缓存是否正在刷新"""
    return _REFRESHING.is_set()


async def _list_server_schemas(server_name: str, config: dict) -> List[Dict]:
    """异步拉取单个 Server 的 Schema"""
    schemas = []
    session = await mcp_manager.get_session(server_name, config)
    tools_response = await session.list_tools()
    for tool in tools_response.tools:
        entry = {
            "server": server_name,
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        }
        # 保留 _meta（含 ui.resourceUri），MCP Apps 的资源发现依赖它
        meta = getattr(tool, "meta", None)
        if isinstance(meta, dict) and meta:
            entry["_meta"] = meta
        schemas.append(entry)
    return schemas


async def _fetch_server_schemas_async(server_name: str, config: dict) -> List[Dict]:
    """拉取单个 Server 的 Schema，超时或失败都只跳过该 Server"""
    try:
        return await asyncio.wait_for(
            _list_server_schemas(server_name, config), timeout=30.0
        )
    except asyncio.TimeoutError:
        print(f"[Warn][MCP] Fetching schema for {server_name} timed out (30s), skipped")
    except Exception as e:
        print(f"[Warn][MCP] Failed to fetch schema for {server_name}: {e}")
    return []


async def _fetch_all_schemas_async() -> List[Dict]:
    """异步并发拉取所有 MCP Server 的 Schema（单服务器慢不再拖垮整体刷新）"""
    servers = load_configs()
    if not servers:
        return []

    results = await asyncio.gather(
        *[
            _fetch_server_schemas_async(server_name, config)
            for server_name, config in servers.items()
        ],
        return_exceptions=True,
    )

    all_schemas = []
    for r in results:
        if isinstance(r, Exception):
            print(f"[Warn][MCP] Failed to fetch schema: {r}")
        elif r:
            all_schemas.extend(r)
    return all_schemas


def _write_cache(schemas: List[Dict]) -> None:
    """把 Schema 写入 JSONL 缓存文件"""
    os.makedirs(os.path.dirname(MCP_SCHEMA_CACHE_FILE), exist_ok=True)

    # 恢复为 JSONL (逐行 JSON) 格式，修复盲测框架报 index out of bounds 的问题
    with open(MCP_SCHEMA_CACHE_FILE, "w", encoding="utf-8") as f:
        for schema in schemas:
            f.write(json.dumps(schema, ensure_ascii=False) + "\n")

    print(f"[Info][MCP] Schema cached to {MCP_SCHEMA_CACHE_FILE}")


def _background_refresh() -> None:
    """后台刷新 Schema，避免阻塞启动时的系统提示构建"""
    try:
        with SCHEMA_LOCK:
            schemas = _run_sync(_fetch_all_schemas_async)
            _write_cache(schemas)
    except Exception as e:
        print(f"[Warn][MCP] Background schema refresh failed: {e}")
    finally:
        _REFRESHING.clear()


def _start_background_refresh() -> None:
    """首次无缓存时异步拉取；已有刷新在进行时不重复启动"""
    with _REFRESH_START_LOCK:
        if _REFRESHING.is_set():
            return
        _REFRESHING.set()
    threading.Thread(
        target=_background_refresh,
        name="MCP-Schema-Refresh",
        daemon=True,
    ).start()


def fetch_and_cache_schemas() -> List[Dict]:
    """同步拉取所有 Schema 并写入 JSONL 文件（供显式刷新调用）"""
    # 先置位再抢锁：把"排队等锁"这段空窗也算进刷新中，避免 fetch 读到上一代缓存
    _REFRESHING.set()
    try:
        with SCHEMA_LOCK:
            schemas = _run_sync(_fetch_all_schemas_async)
            _write_cache(schemas)
            return schemas
    finally:
        _REFRESHING.clear()


def load_cached_schemas() -> List[Dict]:
    """加载缓存的 Schema。

    缓存缺失或损坏时不在调用线程同步拉取（启动路径会因此卡死），
    只启动一次后台刷新并立即返回空列表。
    """
    if not os.path.exists(MCP_SCHEMA_CACHE_FILE):
        _start_background_refresh()
        return []

    with SCHEMA_LOCK:
        try:
            schemas = []
            with open(MCP_SCHEMA_CACHE_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return schemas

                # 向下兼容：同时支持读取 JSON 数组和 JSONL，防止残留文件报错
                if content.startswith("["):
                    schemas = json.loads(content)
                else:
                    for line in content.split("\n"):
                        if line.strip():
                            schemas.append(json.loads(line))
        except Exception as e:
            print(f"[Warn][MCP] Failed to read schema cache: {e}")
            _start_background_refresh()
            return []
        return schemas


def get_server_schemas(server_name: str) -> List[Dict]:
    """获取指定 Server 的 Schema"""
    schemas = load_cached_schemas()
    return [s for s in schemas if s.get("server") == server_name]


def get_tool_schema(server_name: str, tool_name: str) -> Dict:
    """获取指定工具的 Schema"""
    schemas = load_cached_schemas()
    for s in schemas:
        if (
            s.get("server") == server_name
            and s.get("function", {}).get("name") == tool_name
        ):
            return s
    return None


def refresh_schemas() -> List[Dict]:
    """强制刷新 Schema 缓存"""
    return fetch_and_cache_schemas()
