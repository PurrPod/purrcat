"""视觉验收 Worker：模板存在、默认注入浏览器 MCP 信息，并随内置 worker 一起播种。"""

from __future__ import annotations

from src.utils import paradigm_api
from src.utils import initial_templates


def test_default_paradigm_prompts_memory_search_and_injects_genui_chrome():
    text = initial_templates.read_default_paradigm()

    assert "任务开始前应当检索记忆" in text
    assert 'route: "memory"' not in text
    assert "purrcat-genui" in text
    assert "chrome-devtools" in text
    assert "mcp_info" in text


def test_visual_worker_template_uses_browser_mcp_info():
    text = paradigm_api.builtin_worker_text("VISUAL_WORKER.yaml")

    assert "enable: worker" in text
    assert "mcp_info" in text
    assert "chrome-devtools" in text
    assert "summary.txt" in text


def test_ensure_builtin_workers_seeds_visual_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(paradigm_api, "PARADIGMS_DIR", str(tmp_path))

    paradigm_api.ensure_builtin_worker_paradigm()

    default_path = tmp_path / "default_worker.yaml"
    visual_path = tmp_path / "visual_worker.yaml"
    assert default_path.is_file()
    assert visual_path.is_file()
    assert "mcp_info" in visual_path.read_text(encoding="utf-8")
