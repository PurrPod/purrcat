"""Skill l0：SKILL.md 格式硬校验（SPEC-060）。

只做静态检查，不触碰模型、检索与沙盒执行；结论以结构化检查项返回，
供流水线写入 iteration-N/l0.json。
"""

import os
import re

import yaml

from src.tool.utils.token_limit import count_tokens

NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 200
MAX_SKILL_LINES = 500
MAX_SKILL_TOKENS = 5000


def _check(check_id: str, ok: bool, detail: str = "") -> dict:
    return {"id": check_id, "ok": bool(ok), "detail": detail}


def _split_frontmatter(text: str) -> tuple[dict, str | None]:
    """返回 (metadata, error)；无 frontmatter 时 metadata 为空、error 非空。"""
    if not text.startswith("---"):
        return {}, "SKILL.md 必须以 YAML frontmatter（---）开头"
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, "frontmatter 缺少结束分隔符 ---"
    try:
        loaded = yaml.safe_load(parts[1])
    except yaml.YAMLError as e:
        return {}, f"frontmatter YAML 解析失败: {e}"
    if not isinstance(loaded, dict):
        return {}, "frontmatter 必须是 YAML 字典"
    return loaded, None


def validate_skill_md_from_text(
    expected_name: str, skill_dir_name: str, text: str
) -> dict:
    """校验 SKILL.md 文本，返回 passed / checks / metrics / errors。"""
    checks: list[dict] = []

    metadata, frontmatter_error = _split_frontmatter(text)
    checks.append(
        _check("frontmatter", frontmatter_error is None, frontmatter_error or "")
    )

    name = str(metadata.get("name") or "").strip()
    description = str(metadata.get("description") or metadata.get("desc") or "").strip()

    checks.append(
        _check("name_present", bool(name), "缺少 name 字段" if not name else "")
    )
    name_format_ok = bool(NAME_PATTERN.fullmatch(name)) and len(name) <= MAX_NAME_LENGTH
    checks.append(
        _check(
            "name_format",
            name_format_ok,
            ""
            if name_format_ok
            else "name 仅允许小写字母、数字与连字符，且不超过 64 字符",
        )
    )
    name_match_ok = bool(name) and name == expected_name
    checks.append(
        _check(
            "name_matches_dir",
            name_match_ok,
            ""
            if name_match_ok
            else f"name '{name}' 与技能目录名 '{skill_dir_name}' 不一致",
        )
    )

    checks.append(
        _check(
            "description_present",
            bool(description),
            "缺少 description 字段" if not description else "",
        )
    )
    description_ok = 1 <= len(description) <= MAX_DESCRIPTION_LENGTH
    checks.append(
        _check(
            "description_length",
            description_ok,
            ""
            if description_ok
            else f"description 需为 1-{MAX_DESCRIPTION_LENGTH} 字符，当前 {len(description)}",
        )
    )

    line_count = len(text.splitlines())
    lines_ok = line_count <= MAX_SKILL_LINES
    checks.append(
        _check(
            "skill_md_lines",
            lines_ok,
            ""
            if lines_ok
            else f"SKILL.md 为 {line_count} 行，超过 {MAX_SKILL_LINES} 行上限",
        )
    )

    token_count = count_tokens(text)
    tokens_ok = token_count <= MAX_SKILL_TOKENS
    checks.append(
        _check(
            "skill_md_tokens",
            tokens_ok,
            ""
            if tokens_ok
            else f"SKILL.md 为 {token_count} tokens，超过 {MAX_SKILL_TOKENS} tokens 上限",
        )
    )

    errors = [c["detail"] for c in checks if not c["ok"] and c["detail"]]
    return {
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
        "metrics": {
            "name": name,
            "name_length": len(name),
            "description_length": len(description),
            "lines": line_count,
            "tokens": token_count,
        },
        "errors": errors,
    }


def validate_skill_md(skill_dir: str, expected_name: str) -> dict:
    """读取技能目录下的 SKILL.md 并校验。"""
    path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(path):
        return {
            "passed": False,
            "checks": [
                _check("skill_md_exists", False, f"未找到 {path}"),
            ],
            "metrics": {
                "name": "",
                "name_length": 0,
                "description_length": 0,
                "lines": 0,
                "tokens": 0,
            },
            "errors": [f"未找到 {path}"],
        }
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    result = validate_skill_md_from_text(
        expected_name, os.path.basename(skill_dir), text
    )
    result["checks"].insert(0, _check("skill_md_exists", True))
    return result
