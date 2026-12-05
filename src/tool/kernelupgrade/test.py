"""KernelUpgrade(action='test')：代发/直跑架构级测试

全部免审（除 skill 盲测需用户批准外）：
- skill：代发 skill_test（Trigger 免审 + 盲测审批）
- sensor：代发 sensor_test（宿主扮网关体检）
- agentloop / graph：宿主侧直跑静态三重校验（与合并网关同一套权威校验）
- ui-plugin：无架构级测试，需 Agent 沙盒自测
"""

import os

from src.tool.utils.format import error_response, text_response
from src.tool.request.request_operations import submit_request
from src.utils.config import AGENT_VM_DIR
from src.utils.graph_api import graph_file
from .shared import parse_workplace_target


def test_module(t: str, target: str) -> dict:
    if t == "skill":
        return _test_skill(target)
    if t == "sensor":
        return _test_sensor(target)
    if t == "agentloop":
        return _test_agentloop(target)
    if t == "graph":
        return _test_graph(target)
    return error_response(
        "UI 插件无架构级测试：请在沙盒中自测（刷新页面验证交互），确认无误后告知用户。",
        "无架构级测试",
    )


def _test_skill(target: str) -> dict:
    from src.tool.request.request import _validate_skill_test

    err = _validate_skill_test(target)
    if err:
        return error_response(*err)

    has_graph = os.path.exists(graph_file("skill_eval"))
    result = submit_request(
        request_type="skill_test",
        target=target,
        reason="",
        extra={"precheck_started": False, "has_graph": has_graph},
    )

    trigger_note = (
        "测试流水线按 l0 格式校验 → l1 Trigger → l2 CLI 工具检查 → l3 skill-eval 严格串行执行，"
        "任一前序阶段失败立即终止；l0、l1 与 l2 无需审批，系统即将自动启动，"
        "完成后通过系统级通知汇报结果。"
    )
    if not has_graph:
        trigger_note += (
            "\n注意：本地无 skill_eval 测试图，l0/l1/l2 通过后 l3 将被跳过；"
            "如需完整盲测，请用户先安装 skill_eval 测试图，再重新提交申请。"
        )
        blind_note = ""
    else:
        blind_note = (
            "\nl0/l1/l2 通过后，l3 盲测申请会提交用户审批，获批后系统将自动在后台运行，"
            "期间请挂起等待，禁止轮询。"
        )
    uuid = target.split("/")[0]
    skill_name = target.split("/")[-1]
    artifact_note = (
        f"\n产物目录：`/agent_vm/skill_workplace/{uuid}/{skill_name}/evals/iterations/iteration-N/`"
        "（N 为迭代序号；每个测试单元一个 JSON：l0.json / l1.json / l2.json / l3.json，"
        "失败时后续阶段不再产出）"
    )
    return text_response(
        f"{trigger_note}{blind_note}{artifact_note}",
        f"skill_test 已受理: {result['id']}",
    )


def _test_sensor(target: str) -> dict:
    from src.tool.request.request import _validate_sensor_test

    err = _validate_sensor_test(target)
    if err:
        return error_response(*err)

    result = submit_request(
        request_type="sensor_test",
        target=target,
        reason="",
        extra={"eval_started": False},
    )
    uuid = target.split("/")[0]
    return text_response(
        "Sensor 协议体检无需审批，系统即将自动启动（宿主亲自扮演网关实跑你的 sensor），"
        "完成后通过系统级通知汇报结果。\n"
        "体检全绿后才能申请合并；若改动了代码，务必重跑本体检。"
        f"\n产物目录：`/agent_vm/sensor_workplace/{uuid}/iteration-N/`"
        "（N 为迭代序号；内含 benchmark.json、handshake.json、report.html、sensor_stderr.log）",
        f"sensor_test 已受理: {result['id']}",
    )


# ==========================================
# agentloop / graph：宿主侧静态校验（免审，与合并网关同一套权威校验）
# ==========================================
def _split_workplace(target: str) -> tuple[str, str] | None:
    return parse_workplace_target(target)


def _test_agentloop(target: str) -> dict:
    pair = _split_workplace(target)
    if not pair:
        return error_response(
            f"执行失败：target 应为 'uuid/范式名'。当前输入为: '{target}'",
            "路径格式错误",
        )
    workplace_id, name = pair

    from src.evolve.agentloop.validator import validate_agentloop_file

    yaml_path = os.path.join(
        AGENT_VM_DIR, "agentloop_workplace", workplace_id, f"{name}.yaml"
    )
    if not os.path.exists(yaml_path):
        return error_response(
            f"沙盒中未找到 '{name}.yaml'（{yaml_path}）。请确认 target 与工作区一致。",
            "文件不存在",
        )
    report = validate_agentloop_file(yaml_path, expected_name=name)
    return _format_validation_report("agentloop", name, target, report)


def _test_graph(target: str) -> dict:
    pair = _split_workplace(target)
    if not pair:
        return error_response(
            f"执行失败：target 应为 'uuid/图名'。当前输入为: '{target}'",
            "路径格式错误",
        )
    workplace_id, name = pair

    from src.evolve.graph.validator import validate_graph_folder

    folder = os.path.join(AGENT_VM_DIR, "graph_workplace", workplace_id, name)
    if not os.path.exists(os.path.join(folder, "graph.json")):
        return error_response(
            f"沙盒中未找到 '{name}/graph.json'（{folder}）。请确认 target 与工作区一致。",
            "文件不存在",
        )
    report = validate_graph_folder(folder, expected_name=name)
    return _format_validation_report("graph", name, target, report)


def _format_validation_body(kind: str, name: str, target: str, report: dict) -> str:
    """铺开校验报告正文，不含工具响应包装。"""
    checks = report.get("checks", [])
    errs = [c for c in checks if c["level"] == "error" and not c["ok"]]
    warns = [c for c in checks if c["level"] == "warn" and not c["ok"]]

    uuid = target.split("/")[0]
    if kind == "graph":
        report_path = (
            f"/agent_vm/graph_workplace/{uuid}/{name}/evals/outputs/validation.json"
        )
    else:
        report_path = (
            f"/agent_vm/agentloop_workplace/{uuid}/evals/outputs/validation.json"
        )
    artifact_note = (
        "\n产物目录：本次校验由宿主侧直接执行、不向沙盒写文件；"
        f"你在沙盒自跑校验脚本时，报告落在 `{report_path}`。"
    )

    if report.get("ok"):
        body = (
            f"{kind} '{name}' 校验通过（错误 0，警告 {len(warns)}）。\n"
            f"宿主合并网关会重跑同一套校验（防篡改），可直接申请合并。"
        )
    else:
        lines = [
            f"{kind} '{name}' 校验未通过（{len(errs)} 处错误，{len(warns)} 处警告）："
        ]
        for c in errs[:20]:
            detail = f" —— {c['detail']}" if c.get("detail") else ""
            lines.append(f"-{c['title']}{detail}")
        if len(errs) > 20:
            lines.append(f"- …另有 {len(errs) - 20} 处错误")
        lines.append(
            f"\n修正后重跑 KernelUpgrade(action='test', type='{kind}', target='{target}')；全绿后再申请合并。"
        )
        body = "\n".join(lines)

    return body + artifact_note


def _format_validation_report(kind: str, name: str, target: str, report: dict) -> dict:
    """把宿主侧校验报告铺开给 Agent（免审，与合并网关同一事实来源）。"""
    body = _format_validation_body(kind, name, target, report)
    snip = f"{'' if report.get('ok') else ''} {kind} {name} 校验"
    return text_response(body, snip)
