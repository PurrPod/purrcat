"""进化工厂路由：只声明路由与请求模型，编排在 evolve_service。"""

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.server.api import evolve_service

router = APIRouter(prefix="/api/evolve", tags=["Evolution Factory"])


# ==========================================
# 📌 Pydantic 校验模型
# ==========================================
class InitReq(BaseModel):
    type: str = Field(
        default="skill",
        description="工厂类型：skill / mcp / graph / agentloop / sensor",
    )
    name: str = Field(description="插件名称，同时作为沙盒目录名")
    is_upgrade: bool = Field(
        description="是否在已有插件上升级：true 时把现有产物复制进沙盒"
    )
    goal: str = Field(
        default="",
        description="本次构建目标；skill 写入 evals/trace_to_skill.json，其他工厂写入 GOAL.md",
    )
    trace: bool = Field(
        default=False,
        description="是否把来源会话的 Token 快照合并进 evals/trace_to_skill.json（trace2skill 入口）",
    )
    session_id: str = Field(default="", description="来源会话 id；为空时取当前活跃会话")


class FileUpdateReq(BaseModel):
    content: str = Field(description="写入沙盒文件的完整内容")


class TestRunReq(BaseModel):
    type: str = Field(
        default="skill",
        description="工厂类型：skill / sensor / graph / agentloop / mcp",
    )
    workplace_id: str = Field(description="沙盒工作区 id")
    name: str = Field(description="插件名称")
    session_id: str = Field(default="main", description="用于跑评测的会话 id")


class HandleReq(BaseModel):
    type: str = Field(
        default="skill",
        description="工厂类型：skill / sensor / graph / agentloop / mcp",
    )
    workplace_id: str = Field(description="沙盒工作区 id")
    name: str = Field(description="插件名称")
    is_approved: bool = Field(description="是否通过本次加工结果")
    reject_reason: Optional[str] = Field(
        default="", description="驳回原因；仅在 is_approved=false 时使用"
    )


class RollbackReq(BaseModel):
    type: str = Field(
        default="skill",
        description="工厂类型：skill / sensor / graph / agentloop / mcp",
    )
    name: str = Field(description="插件名称")


class ParadigmSaveReq(BaseModel):
    data: dict = Field(description="结构化 AgentLoop 范式对象，序列化后写入沙盒 YAML")


class RevealReq(BaseModel):
    type: str = Field(
        default="skill",
        description="工厂类型：skill / sensor / graph / agentloop / mcp",
    )
    workplace_id: str = Field(description="沙盒工作区 id")


@router.get("/list")
def list_workplaces(type: str = "skill"):
    """扫描指定加工厂的沙盒列表"""
    return evolve_service.scan_workplaces(type)


@router.post("/init")
def init_sandbox_api(req: InitReq):
    return evolve_service.init_sandbox(
        req.type, req.name, req.is_upgrade, req.goal, req.trace, req.session_id
    )


@router.get("/file")
def get_file_api(workplace_id: str, name: str, type: str = "skill", filename: str = ""):
    return evolve_service.read_sandbox_files(type, workplace_id, name, filename)


@router.put("/file")
def update_file_api(
    workplace_id: str, name: str, filename: str, req: FileUpdateReq, type: str = "skill"
):
    return evolve_service.write_sandbox_file(
        type, workplace_id, name, filename, req.content
    )


@router.get("/paradigm")
def get_sandbox_paradigm_api(workplace_id: str, name: str):
    """读取沙盒内 AgentLoop 范式（YAML）并解析为结构化对象（供面板编辑器加载）。"""
    return evolve_service.read_sandbox_paradigm(workplace_id, name)


@router.post("/paradigm")
def save_sandbox_paradigm_api(workplace_id: str, name: str, req: ParadigmSaveReq):
    """把结构化对象序列化回沙盒内 <name>.yaml（面板编辑器的「保存到沙盒」）。"""
    return evolve_service.save_sandbox_paradigm(workplace_id, name, req.data)


@router.post("/reveal")
def reveal_workplace_api(req: RevealReq):
    """在系统文件管理器中打开沙盒工作区目录（skill / sensor 详情的「查看文件」）。"""
    return evolve_service.reveal_workplace(req.type, req.workplace_id)


@router.post("/test/run")
def run_evals_api(req: TestRunReq):
    return evolve_service.run_evals(
        req.type, req.workplace_id, req.name, req.session_id
    )


@router.get("/test/iterations")
def list_iterations_api(workplace_id: str, type: str = "skill"):
    return evolve_service.list_iterations(type, workplace_id)


@router.get("/test/report")
def get_eval_report_api(
    workplace_id: str, name: str, type: str = "skill", iteration: Optional[int] = None
):
    """读取某轮评测结果：skill 返回结构化阶段 JSON，其他类型返回 HTML 报告。"""
    return evolve_service.read_eval_report(type, workplace_id, iteration)


@router.get("/test/benchmark")
def get_benchmark_api(
    workplace_id: str, type: str = "sensor", iteration: Optional[int] = None
):
    """读取某轮体检的结构化结论（benchmark.json），供前端展示逐条判据与未覆盖项"""
    return evolve_service.read_benchmark(type, workplace_id, iteration)


@router.get("/diff")
def get_diff_api(workplace_id: str, name: str, type: str = "skill"):
    return evolve_service.build_diff(type, workplace_id, name)


@router.post("/handle")
def handle_request_api(req: HandleReq):
    return evolve_service.handle_request(
        req.type, req.workplace_id, req.name, req.is_approved, req.reject_reason
    )


@router.post("/rollback")
def rollback_skill_api(req: RollbackReq):
    return evolve_service.rollback(req.type, req.name)


@router.delete("/workplace/{workplace_id}")
def delete_workplace_api(workplace_id: str, type: str = "skill"):
    """前端手动彻底删除工厂沙盒"""
    return evolve_service.delete_workplace(workplace_id, type)
