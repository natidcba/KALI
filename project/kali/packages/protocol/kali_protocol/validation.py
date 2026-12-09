"""Small strict JSON-Schema subset validator (type, enum, const, string/number/array/object limits)."""
from __future__ import annotations

import re
from typing import Any


class ValidationError(ValueError):
    pass


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "null":
        return value is None
    raise ValidationError(f"unknown schema type {expected!r}")


def validate(value: Any, schema: dict, path: str = "$", _depth: int = 0) -> None:
    if _depth > 8:
        raise ValidationError(f"{path}: nesting too deep")
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_type_ok(value, x) for x in types):
            raise ValidationError(f"{path}: expected {'/'.join(types)}")
    if "const" in schema and value != schema["const"]:
        raise ValidationError(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValidationError(f"{path}: must be one of {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValidationError(f"{path}: too short")
        if len(value) > schema.get("maxLength", 1_000_000):
            raise ValidationError(f"{path}: too long")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise ValidationError(f"{path}: invalid format")
        if "\x00" in value:
            raise ValidationError(f"{path}: NUL not allowed")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValidationError(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValidationError(f"{path}: above maximum")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 10_000):
            raise ValidationError(f"{path}: wrong number of items")
        if schema.get("uniqueItems") and len({repr(v) for v in value}) != len(value):
            raise ValidationError(f"{path}: items must be unique")
        if "items" in schema:
            for i, item in enumerate(value):
                validate(item, schema["items"], f"{path}[{i}]", _depth + 1)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in value:
                raise ValidationError(f"{path}: missing required '{req}'")
        extra = schema.get("additionalProperties", True)
        for k, v in value.items():
            if k in props:
                validate(v, props[k], f"{path}.{k}", _depth + 1)
            elif extra is False:
                raise ValidationError(f"{path}: unexpected property '{k}'")
            elif isinstance(extra, dict):
                validate(v, extra, f"{path}.{k}", _depth + 1)
