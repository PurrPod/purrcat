"""技能测试线程状态：合并前据此判断是否与 skill-eval 冲突。"""

from __future__ import annotations

import threading

from src.evolve.skill.eval_state import (
    eval_thread_name,
    is_skill_test_running,
    precheck_thread_name,
)


def _waiting() -> tuple[threading.Thread, threading.Event]:
    release = threading.Event()

    def body():
        release.wait(2)

    return threading.Thread(target=body, daemon=True), release


def test_not_running_without_threads():
    assert not is_skill_test_running("wid")


def test_detects_running_eval_thread():
    thread, release = _waiting()
    thread.name = eval_thread_name("wid")
    thread.start()
    try:
        assert is_skill_test_running("wid")
        assert not is_skill_test_running("other")
    finally:
        release.set()
        thread.join(2)


def test_detects_running_precheck_thread():
    thread, release = _waiting()
    thread.name = precheck_thread_name("wid")
    thread.start()
    try:
        assert is_skill_test_running("wid")
    finally:
        release.set()
        thread.join(2)


def test_ignores_finished_thread():
    thread = threading.Thread(target=lambda: None, name=eval_thread_name("wid"))
    thread.start()
    thread.join(2)
    assert not is_skill_test_running("wid")
