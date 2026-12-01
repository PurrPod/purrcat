"""SKILL.md frontmatter 解析（SPEC-013）：块标量、引号与非法 YAML 回退。"""

from __future__ import annotations

from pathlib import Path

from src.utils.skill_helper import _parse_skill_md


def _write_skill(tmp_path, frontmatter: str, body: str = "正文") -> str:
    target = tmp_path / "SKILL.md"
    target.write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")
    return str(target)


def test_folded_block_scalar_becomes_single_line(tmp_path):
    path = _write_skill(
        tmp_path,
        "name: general-video\ndescription: >\n  生成视频时使用。\n  支持多行说明。",
    )

    parsed = _parse_skill_md(Path(path))

    assert parsed["metadata"]["name"] == "general-video"
    assert parsed["metadata"]["description"] == "生成视频时使用。 支持多行说明。"
    assert parsed["content"] == "正文"


def test_literal_block_scalar_keeps_newlines(tmp_path):
    path = _write_skill(
        tmp_path,
        "name: hyperframes\ndescription: |\n  第一行\n  第二行",
    )

    desc = _parse_skill_md(Path(path))["metadata"]["description"]

    assert desc == "第一行\n第二行"


def test_quoted_description_is_unquoted(tmp_path):
    path = _write_skill(tmp_path, 'name: audio\ndescription: "生成音频时使用"')

    desc = _parse_skill_md(Path(path))["metadata"]["description"]

    assert desc == "生成音频时使用"


def test_invalid_yaml_falls_back_to_line_parser(tmp_path):
    path = _write_skill(
        tmp_path,
        "name: broken\ndescription: Use this skill when: the user asks",
    )

    metadata = _parse_skill_md(Path(path))["metadata"]

    assert metadata["name"] == "broken"
    assert metadata["description"] == "Use this skill when: the user asks"
