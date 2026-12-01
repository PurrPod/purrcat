"""OpenAPI 契约：请求体字段必须自带语义说明。

字段含义写进 Pydantic 模型后，``GET /openapi.json`` 与生成的 API 文档
都会携带 description，外部 Agent 不必再靠猜或翻手写手册。
"""

from __future__ import annotations

METHODS = ("get", "post", "put", "patch", "delete")


def _request_schema_names(spec: dict) -> set[str]:
    names: set[str] = set()
    for path_item in spec.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for method in METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            body = operation.get("requestBody")
            if not isinstance(body, dict):
                continue
            for media in body.get("content", {}).values():
                schema = media.get("schema") or {}
                ref = str(schema.get("$ref") or "")
                if ref.startswith("#/components/schemas/"):
                    names.add(ref.rsplit("/", 1)[-1])
    return names


def test_request_body_fields_have_descriptions():
    from src.server.app import create_app

    spec = create_app().openapi()
    schemas = spec.get("components", {}).get("schemas", {})

    missing: list[str] = []
    for name in sorted(_request_schema_names(spec)):
        properties = schemas.get(name, {}).get("properties", {})
        for field_name, field_schema in properties.items():
            if not isinstance(field_schema, dict):
                field_schema = {}
            if not str(field_schema.get("description") or "").strip():
                missing.append(f"{name}.{field_name}")

    assert not missing, "以下请求体字段缺少 description：" + ", ".join(missing)
