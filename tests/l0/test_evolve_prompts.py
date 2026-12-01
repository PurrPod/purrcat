"""Evolve 提示词/指南/脚手架模板的逐字锁定（SPEC-013）。"""

from __future__ import annotations

import hashlib

from src.evolve.agentloop import factory as agentloop_factory
from src.evolve.graph import factory as graph_factory
from src.evolve.sensor import factory as sensor_factory
from src.evolve.skill.guide_generator import generate_skill_guide
from src.evolve.skill.prompts import build_expected_output_prompt
from src.evolve.ui_plugin import factory as ui_plugin_factory


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_guide_outputs_are_byte_identical():
    # 重构只允许搬动模板，不允许改写内容；哈希即逐字锁。
    assert _sha(generate_skill_guide("demo")) == (
        "dac1839b391234533b4537d3bd1f749b8fea326e59e861d33649e59361c044d9"
    )


def test_goal_is_injected_into_every_guide():
    goal = "构建一个演示目标"
    assert goal in generate_skill_guide("demo", goal)


def test_skill_eval_prompt_keeps_order_and_checklist_format():
    prompt = build_expected_output_prompt("预期结果", ["断言一", "断言二"])
    assert prompt == (
        "【预期结果】\n预期结果\n\n【硬性断言检查清单(Assertions)】\n- 断言一\n- 断言二"
    )


def test_generated_scaffolds_are_byte_identical():
    assert _sha(sensor_factory._skeleton("demo")) == (
        "8b556b1ff1ff3c6410495052414159231a86ad8e40f17e8a4e5b1c7740267e91"
    )
    assert _sha(sensor_factory._config_template("demo")) == (
        "67c1934f7afdc97a7fd13d8ef5b284ca81a45c10e77b0d3dc77955be68c7574e"
    )
    assert _sha(sensor_factory._gateway_probe()) == (
        "b8d6b119452ac10b21e0cf30de5201d153c3c74f2941a1f414dc61f1d451c5b1"
    )
    assert _sha(agentloop_factory._skeleton("demo")) == (
        "eaae832bd43fb91254ef86218fd22b3aaceeb0cfa9d506e7cb3c36e6aea37ad6"
    )
    # graph 骨架是 dict，逐字锁用序列化文本。
    assert _sha(str(graph_factory._skeleton("demo"))) == (
        "f0e416310b3362e5aa8254c4a1d5f0e6db55a6e107ae954b8e4756d31d00d51e"
    )
    assert _sha(ui_plugin_factory.INDEX_HTML_TPL) == (
        "b951e07173b1f80ac23f27db79a72fff43b1e38fd396d4e85420b77575bba0cd"
    )
