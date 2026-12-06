"""Agent Loop（paradigm）配置文件管理 API。

约定：GET/POST/DELETE 的 {name} 均为不带 .yaml 后缀的文件名；
POST 会整体覆盖写回，天然承担“新建”与“保存”两种语义。
"""

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.utils import paradigm_api as pa

router = APIRouter(prefix="/api/paradigms", tags=["Paradigms"])


class PinParadigmReq(BaseModel):
    name: str = Field(
        default="",
        description="要固定的 AgentLoop 名；空串或 default 表示取消固定",
    )


@router.get("")
def list_paradigms_api(
    include_workers: bool = Query(
        default=False,
        description="是否包含 enable 仅含 worker 的后台 AgentLoop（插件管理用）",
    ),
) -> Dict[str, Any]:
    """列出 paradigms 目录下的文件，并返回新会话优先使用的固定项。

    默认只返回 enable 含 main 的聊天范式；include_workers=true 时带上 worker，
    供插件管理编辑内置 worker。
    """
    try:
        files = pa.list_paradigms(include_workers=include_workers)
    except Exception as e:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "default": pa.DEFAULT_FILE_BASE,
        "pinned": pa.get_pinned_paradigm(),
        "files": files,
    }


@router.post("/pin")
def pin_paradigm_api(req: PinParadigmReq) -> Dict[str, Any]:
    """固定/取消固定一个 AgentLoop；空名表示取消。"""
    try:
        pinned = pa.set_pinned_paradigm(req.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "pinned": pinned}


@router.post("/reset")
def reset_paradigm_api() -> Dict[str, Any]:
    """把默认 default.yaml 覆盖为随包模板（其它自定义 loop 不受影响）。"""
    try:
        path = pa.reset_default_paradigm()
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {"ok": True, "name": pa.DEFAULT_FILE_BASE, "path": path}


@router.get("/{name}")
def get_paradigm_api(name: str) -> Dict[str, Any]:
    """读取某个 paradigm 的完整结构化内容（含 hooks）。"""
    try:
        data = pa.load_paradigm(name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=f"paradigm 不存在: {e}") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"name": pa.safe_name(name), "data": data}


@router.post("/{name}")
def save_paradigm_api(name: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """整体写回（新建/保存同一接口）。body: { "data": {...} }"""
    data = body.get("data") if isinstance(body, dict) else None
    try:
        if not isinstance(data, dict):
            raise ValueError("data 必须是一个 YAML 对象")
        path = pa.save_paradigm(name, data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "name": pa.safe_name(name), "path": path}


@router.delete("/{name}")
def delete_paradigm_api(name: str) -> Dict[str, Any]:
    """删除指定 paradigm（默认 default.yaml 除外）。"""
    try:
        pa.delete_paradigm(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "name": pa._safe_name(name)}
