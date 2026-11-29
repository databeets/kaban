"""The small part of JSON Schema 2020-12 that the tools' input schemas use
(design decision 8), and a checker for it.

The tool schemas are written in this subset only; a test walks every schema
and fails on any other keyword, so what is published and what is checked
cannot drift apart.
"""

import json
from typing import Any

from kaban_client.shapes import JsonObject

KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "minLength",
        "minimum",
        "maximum",
        "enum",
        "items",
        "uniqueItems",
        "description",
    }
)

_TYPE_WORDS = {
    "object": "an object",
    "array": "a list",
    "string": "a string",
    "integer": "an integer",
    "number": "a number",
    "boolean": "true or false",
    "null": "null",
}


def _is_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if name == "integer":
        return isinstance(value, int) or value.is_integer()
    return name == "number"


def _types(schema: JsonObject) -> list[str]:
    kind = schema.get("type")
    if kind is None:
        return []
    return [kind] if isinstance(kind, str) else list(kind)


def _range_words(schema: JsonObject) -> str:
    low, high = schema.get("minimum"), schema.get("maximum")
    if low is not None and high is not None:
        return f"from {low:g} to {high:g}"
    if low is not None:
        return f"of at least {low:g}"
    return f"of at most {high:g}"


def check(value: Any, schema: JsonObject, path: str = "") -> str | None:
    """The first way `value` fails `schema`, as a message that starts with the
    argument's path (`impact: must be ...`), or `None` when it fits."""
    where = f"{path}: " if path else ""
    types = _types(schema)
    if types and not any(_is_type(value, name) for name in types):
        wanted = " or ".join(_TYPE_WORDS[name] for name in types)
        if "integer" in types and _range_words_apply(schema):
            wanted = f"an integer {_range_words(schema)}"
        return f"{where}must be {wanted}"
    if isinstance(value, str) and has_surrogate(value):
        return f"{where}must be valid Unicode text"
    if "enum" in schema and value not in schema["enum"]:
        choices = ", ".join(json.dumps(choice) for choice in schema["enum"])
        return f"{where}must be one of {choices}"
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        return f"{where}must not be empty"
    if _is_number(value) and _out_of_range(value, schema):
        kind = "an integer" if "integer" in types else "a number"
        return f"{where}must be {kind} {_range_words(schema)}"
    if isinstance(value, list):
        return _check_list(value, schema, path)
    if isinstance(value, dict):
        return _check_object(value, schema, path)
    return None


def has_surrogate(text: str) -> bool:
    """Whether `text` holds a lone surrogate, which a JSON escape can give but
    which is not Unicode text and cannot be sent as UTF-8."""
    return any(0xD800 <= ord(char) <= 0xDFFF for char in text)


def _range_words_apply(schema: JsonObject) -> bool:
    return "minimum" in schema or "maximum" in schema


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _out_of_range(value: float, schema: JsonObject) -> bool:
    low, high = schema.get("minimum"), schema.get("maximum")
    return (low is not None and value < low) or (high is not None and value > high)


def _check_list(value: list[Any], schema: JsonObject, path: str) -> str | None:
    items = schema.get("items")
    if items is not None:
        for index, item in enumerate(value):
            problem = check(item, items, f"{path}[{index}]")
            if problem is not None:
                return problem
    if schema.get("uniqueItems"):
        seen: set[str] = set()
        for item in value:
            key = json.dumps(item, sort_keys=True)
            if key in seen:
                return f"{path}: must not hold the same value twice"
            seen.add(key)
    return None


def _check_object(value: JsonObject, schema: JsonObject, path: str) -> str | None:
    properties: JsonObject = schema.get("properties", {})
    prefix = f"{path}." if path else ""
    for name in schema.get("required", []):
        if name not in value:
            return f"{prefix}{name}: required argument missing"
    if schema.get("additionalProperties") is False:
        for name in value:
            if name not in properties:
                return f"{prefix}{name}: unknown argument"
    for name, item in value.items():
        if name in properties:
            problem = check(item, properties[name], f"{prefix}{name}")
            if problem is not None:
                return problem
    return None


def coerce(value: Any, schema: JsonObject) -> Any:
    """`value`, already checked, with each whole number given as `2.0` where an
    integer is wanted turned into `2`, so it is sent as an integer."""
    types = _types(schema)
    if isinstance(value, float) and "integer" in types and "number" not in types:
        return int(value)
    if isinstance(value, list) and "items" in schema:
        return [coerce(item, schema["items"]) for item in value]
    if isinstance(value, dict):
        properties: JsonObject = schema.get("properties", {})
        return {
            name: coerce(item, properties[name]) if name in properties else item
            for name, item in value.items()
        }
    return value


def unknown_keywords(schema: Any, path: str = "") -> list[str]:
    """Every keyword in `schema` outside the subset, with where it is."""
    found: list[str] = []
    if not isinstance(schema, dict):
        return [f"{path or '<root>'}: not a schema object"]
    for key, value in schema.items():
        if key not in KEYWORDS:
            found.append(f"{path or '<root>'}: {key}")
        elif key == "properties":
            for name, sub in value.items():
                found += unknown_keywords(sub, f"{path}.{name}")
        elif key == "items":
            found += unknown_keywords(value, f"{path}[]")
    return found
