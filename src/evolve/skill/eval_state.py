"""技能测试运行状态：合并前据此阻止与 skill-eval 冲突的操作。"""

import threading


def eval_thread_name(workplace_id: str) -> str:
    return f"SkillEval_{workplace_id}"


def precheck_thread_name(workplace_id: str) -> str:
    return f"SkillPrecheck_{workplace_id}"


def is_skill_test_running(workplace_id: str) -> bool:
    """l0/l1/l2 预检或 l3 skill-eval 仍在后台线程中运行。"""
    names = {eval_thread_name(workplace_id), precheck_thread_name(workplace_id)}
    return any(t.is_alive() and t.name in names for t in threading.enumerate())
