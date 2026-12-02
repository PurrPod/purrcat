import os
import traceback
from fastapi import APIRouter, HTTPException, Body

from src.utils.config import AGENT_CORE_DIR

router = APIRouter(prefix="/api/memory", tags=["Memory System"])


# 🌟 src.memory 会连带导入嵌入模型/记忆 worker（约 1s），全部下沉到各自 handler，
#    避免为了注册路由把整个记忆栈压在启动路径上。


@router.get("/events")
def get_events(offset: int = 0, limit: int = 20):
    """分页读取事件记忆。"""
    try:
        from src.memory import get_store

        store = get_store()
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        return {
            "items": store.list_events(limit=limit, offset=offset),
            "total": store.count_events(),
            "offset": offset,
            "limit": limit,
        }
    except Exception:
        traceback.print_exc()
        return {"items": [], "total": 0, "offset": offset, "limit": limit}


@router.get("/profiles")
def get_profiles(offset: int = 0, limit: int = 20):
    """分页读取用户画像。"""
    try:
        from src.memory import get_store

        store = get_store()
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        return {
            "items": store.list_profiles(limit=limit, offset=offset),
            "total": store.count_profiles(),
            "offset": offset,
            "limit": limit,
        }
    except Exception:
        traceback.print_exc()
        return {"items": [], "total": 0, "offset": offset, "limit": limit}


@router.put("/events/{event_id}")
def update_event(event_id: str, payload: dict = Body(...)):
    """更新事件正文；ID、来源与创建时间保持不变。"""
    return _update_record(event_id, payload)


@router.put("/profiles/{profile_id}")
def update_profile(profile_id: str, payload: dict = Body(...)):
    """更新画像正文；ID、来源与创建时间保持不变。"""
    return _update_record(profile_id, payload)


@router.get("/dreaming")
def get_dreaming():
    """Dreaming 开关、上次执行时间与运行状态。"""
    from src.memory.dreaming import get_dreaming_status

    return get_dreaming_status()


@router.put("/dreaming")
def update_dreaming(payload: dict = Body(...)):
    """开启/关闭每日 Dreaming。"""
    if "enabled" not in payload:
        raise HTTPException(status_code=400, detail="缺少 enabled")
    enabled = payload.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
    from src.memory.dreaming import set_dreaming_enabled

    return set_dreaming_enabled(enabled)


@router.post("/dreaming/run")
def run_dreaming():
    """手动触发一次 Dreaming；关闭自动开关时也可使用。"""
    from src.memory.dreaming import trigger_dreaming

    result = trigger_dreaming()
    if not result.get("started"):
        raise HTTPException(status_code=409, detail="Dreaming 正在运行")
    return result


@router.post("/dreaming/cancel")
def cancel_dreaming():
    """中止正在运行的 Dreaming；未运行时返回 409。"""
    from src.memory.dreaming import cancel_dreaming

    result = cancel_dreaming()
    if not result.get("cancelled"):
        raise HTTPException(status_code=409, detail="Dreaming 未在运行")
    return result


def _update_record(record_id: str, payload: dict):
    try:
        from src.memory import update_record

        content = payload.get("content", "")
        record = update_record(record_id, content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    return {"status": "success", "item": record}


@router.get("/experiences")
def get_experiences():
    try:
        from src.memory import get_recent_experiences

        return get_recent_experiences(limit=30)
    except Exception:
        traceback.print_exc()
        return []


@router.get("/graph")
def get_graph():
    try:
        from src.memory import get_memory_graph

        return get_memory_graph()
    except Exception:
        traceback.print_exc()
        return {"nodes": [], "edges": []}


@router.get("/search")
def search(q: str = "", mode: str = "hybrid"):
    if not q:
        return {"result": ""}
    try:
        from src.memory import search_memory

        return {"result": search_memory(query=q, filters={"mode": mode})}
    except Exception as e:
        return {"result": f"搜索失败: {e}"}


@router.delete("/experiences/{exp_id}")
def delete_experience(exp_id: str):
    """删除用户画像记录（SQLite 硬删）"""
    try:
        from src.memory import delete_record

        if delete_record(exp_id):
            return {"status": "success", "message": "记录已删除"}
        raise HTTPException(status_code=404, detail="记录不存在")
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/events/{event_id}")
def delete_event(event_id: str):
    """删除事件记录（SQLite + FTS + outbox）"""
    try:
        from src.memory import delete_record

        if delete_record(event_id):
            return {"status": "success", "message": "事件已删除"}
        raise HTTPException(status_code=404, detail="事件不存在")
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/graph/relation")
def delete_relation(source_node_id: str, target_node_id: str):
    """物理删除图谱关系边"""
    try:
        from src.memory.purrmemo.core.storage.graph_engine import GraphEngine

        engine = GraphEngine()
        if engine.delete_relation(source_node_id, target_node_id):
            return {"status": "success", "message": "关系边已删除"}
        raise HTTPException(status_code=404, detail="未找到该关系边")
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# 🌟 修改后：基于 AGENT_CORE_DIR 的 MEMORY.md 读写 API
# ==========================================


@router.get("/markdown")
def get_memory_markdown_api():
    """读取 .purrcat/core/MEMORY.md 文件内容"""
    try:
        # 🌟 路径切换为 AGENT_CORE_DIR
        file_path = os.path.join(AGENT_CORE_DIR, "MEMORY.md")
        if not os.path.exists(file_path):
            return {"content": ""}

        with open(file_path, "r", encoding="utf-8") as f:
            return {"content": f.read()}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"读取 MEMORY.md 失败: {str(e)}")


@router.put("/markdown")
def update_memory_markdown_api(payload: dict = Body(...)):
    """保存并覆盖写入 .purrcat/core/MEMORY.md 文件"""
    try:
        content = payload.get("content", "")
        # 🌟 路径切换为 AGENT_CORE_DIR
        file_path = os.path.join(AGENT_CORE_DIR, "MEMORY.md")

        # 确保父级目录 .purrcat/core 存在
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        return {"status": "success", "message": "MEMORY.md 已成功落盘保存"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"保存 MEMORY.md 失败: {str(e)}")
