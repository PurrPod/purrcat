"""Search 工具主入口 - 统一调度 web/local/skill/mcp (API 与渲染完全解耦版)"""

import json
import traceback
from typing import Dict, Any

from src.tool.search import _shared
from src.tool.search.mcp_search import mcp_search
from src.tool.search.skill_search import search_skills
from src.tool.search.web_search import web_search
from src.tool.utils.format import error_response, text_response, warning_response

# 本地能力检索的默认置信度阈值：低于该分数的技能/MCP 工具直接丢弃
DEFAULT_MIN_SCORE = 0.30


def parse_min_score(raw) -> float:
    """解析置信度阈值：非法值回退默认，结果夹紧到 0–1。"""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_MIN_SCORE
    return max(0.0, min(value, 1.0))


def raw_search(
    route: str,
    query: str,
    topk: int = 5,
    min_score: float = DEFAULT_MIN_SCORE,
    mode: str = "hybrid",
    **kwargs,
) -> Dict[str, Any]:
    """
    底层纯净的搜索 API，返回标准结构化字典（JSON 友好），供项目其他部分直接解析调用。

    返回字典结构示例:
    {
        "status": "success" | "warning" | "error",
        "message": "提示或错误信息",
        "route": "web" | "local" | "skill" | "mcp",
        "data": { ... 路由对应的数据 ... }
    }
    """
    try:
        route = route.strip().lower() if route else ""
        query = query.strip() if query else ""

        valid_routes = ["web", "local", "skill", "mcp"]
        if route not in valid_routes:
            return {
                "status": "error",
                "message": f"无效的路由类型: {route}。支持的路由: {', '.join(valid_routes)}",
                "data": {},
            }

        if not query:
            return {"status": "error", "message": "查询词不能为空", "data": {}}

        try:
            topk = int(topk) if topk else 5
            if topk > 15:
                topk = 15
        except ValueError:
            return {"status": "error", "message": "topk 参数必须是整数。", "data": {}}

        # ---- 路由 1: Web 互联网搜索 ----
        if route == "web":
            results, error = web_search(query, topk)
            if error:
                return {
                    "status": "warning",
                    "message": f"Web搜索失败: {error}",
                    "route": "web",
                    "data": {"results": []},
                }
            return {
                "status": "success",
                "message": f"成功获取 {len(results)} 条 Web 搜索结果",
                "route": "web",
                "data": {"results": results},
            }

        # ---- 路由 2, 3, 4: 本地能力搜索 (支持单查与混查) ----
        mode = _shared.normalize_mode(mode)
        if mode == "regex" and _shared.compile_pattern(query) is None:
            return {
                "status": "warning",
                "message": "正则表达式无效或过长（上限 200 字符）",
                "route": route,
                "data": {"skills": [], "mcp_tools": []},
            }

        skill_results, skill_err = [], None
        mcp_results, mcp_err = [], None
        threshold = parse_min_score(min_score)

        if route in ["local", "skill"]:
            skill_results, skill_err = search_skills(query, topk, mode)

        if route in ["local", "mcp"]:
            mcp_results, mcp_err = mcp_search(query, topk, mode)

        # 置信度过滤：只对 hybrid / semantic 的相似度分数生效
        if mode in ("hybrid", "semantic"):
            skill_results = [
                item
                for item in (skill_results or [])
                if float(item.get("score") or 0) >= threshold
            ]
            mcp_results = [
                item
                for item in (mcp_results or [])
                if float(item.get("score") or 0) >= threshold
            ]

        # 检查是否全部失败
        if (
            (route == "skill" and skill_err)
            or (route == "mcp" and mcp_err)
            or (route == "local" and skill_err and mcp_err)
        ):
            return {
                "status": "warning",
                "message": f"搜索失败: Skill({skill_err}) | MCP({mcp_err})",
                "route": route,
                "data": {"skills": [], "mcp_tools": []},
            }

        return {
            "status": "success",
            "message": f"本地能力({route})检索成功",
            "route": route,
            "data": {
                "skills": skill_results or [],
                "mcp_tools": mcp_results or [],
                "errors": {"skill_error": skill_err, "mcp_error": mcp_err},
            },
        }

    except Exception as e:
        traceback.print_exc()
        return {
            "status": "error",
            "message": f"搜索内核运行时异常: {str(e)}",
            "data": {},
        }


def Search(
    route: str,
    query: str,
    topk: int = 5,
    min_score: float = DEFAULT_MIN_SCORE,
    mode: str = "hybrid",
    **kwargs,
) -> str:
    """
    面向大模型（LLM）的 Agent 工具接口。
    内部调用 raw_search API，将结构化数据转为模型可读内容：web 路由返回结构化 JSON，
    其余路由返回压缩 Markdown 文本。
    min_score 为本地能力（skill/mcp/local）的置信度阈值，默认 0.30。
    mode 为检索方式：hybrid（默认）/ semantic / bm25 / regex；regex 时 query 即正则。
    """
    api_response = raw_search(
        route, query, topk, min_score=min_score, mode=mode, **kwargs
    )

    status = api_response["status"]
    message = api_response["message"]

    if status == "error":
        return error_response(message, "参数错误" if "参数" in message else "系统错误")
    if status == "warning":
        return warning_response(message, f"{api_response['route']}搜索失败")

    route_type = api_response["route"]
    response_data = api_response["data"]

    # ---- 渲染 Web 结果：返回结构化 JSON，供模型引用与前端渲染链接卡片 ----
    if route_type == "web":
        results = response_data["results"]
        payload = {
            "query": query,
            "results": [
                {
                    "title": str(res.get("title") or "").strip(),
                    "url": str(res.get("url") or "").strip(),
                    "snippet": str(res.get("snippet") or "").strip(),
                }
                for res in results
            ],
            "hint": "需要阅读完整详情时，用 Fetch(source='web', url=...) 获取正文。",
        }
        return text_response(
            json.dumps(payload, ensure_ascii=False), f"Web | {len(results)}条结果"
        )

    # ---- 渲染 Local/Skill/MCP 结果：结构化 JSON，供模型引用与前端渲染能力卡片 ----
    skills = response_data.get("skills", [])
    mcp_tools = response_data.get("mcp_tools", [])

    def _clip(raw) -> str:
        return str(raw or "").replace("\n", " ").strip()[:80]

    payload: Dict[str, Any] = {"query": query, "route": route_type}
    if route_type in ["local", "skill"]:
        payload["skills"] = [
            {
                "name": str((res.get("skill") or {}).get("name") or "unknown"),
                "description": _clip((res.get("skill") or {}).get("description")),
                "score": res.get("score", 0),
            }
            for res in skills
        ]
    if route_type in ["local", "mcp"]:
        payload["mcp_tools"] = [
            {
                "server": str(res.get("server_name") or ""),
                "tool": str(res.get("tool_name") or "unknown"),
                "description": _clip(res.get("description")),
                "score": res.get("score", 0),
            }
            for res in mcp_tools
        ]
    payload["hint"] = (
        "需要完整参数与细节时，用 Fetch(source='skill'|'mcp', name=...) 获取。"
    )

    total_hits = len(skills) + len(mcp_tools)
    return text_response(
        json.dumps(payload, ensure_ascii=False),
        f"{route_type.capitalize()} | 命中{total_hits}个能力",
    )
