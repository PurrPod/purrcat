"""Worker（executor）列表：合并 graph 与 enable: worker 的 agentloop。"""

from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from src.harness.executor import list_workers

router = APIRouter(prefix="/api/workers", tags=["Workers"])


@router.get("", response_model=List[Dict[str, Any]])
def list_workers_api() -> List[Dict[str, Any]]:
    """返回可用派发单元：{kind, name, description, model, schema}。"""
    try:
        return list_workers()
    except Exception as e:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(e)) from e
