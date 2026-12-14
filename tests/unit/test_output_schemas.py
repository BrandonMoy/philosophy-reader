"""Every output schema is sent to the API as is, so it must avoid keywords structured output rejects."""

import json
from pathlib import Path

import pytest

SCHEMAS = sorted((Path(__file__).resolve().parents[2] / "src" / "philreader" / "render" / "schemas").glob("*.json"))
UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
               "minLength", "maxLength", "maxItems", "uniqueItems"}


def keywords(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            if key == "properties":  # these keys are field names, not keywords
                for child in value.values():
                    yield from keywords(child)
            else:
                yield from keywords(value)
    elif isinstance(node, list):
        for child in node:
            yield from keywords(child)


@pytest.mark.parametrize("path", SCHEMAS, ids=lambda p: p.stem)
def test_schema_uses_only_supported_keywords(path):
    found = UNSUPPORTED & set(keywords(json.loads(path.read_text(encoding="utf-8"))))
    assert not found, f"{path.name}: {sorted(found)}"
