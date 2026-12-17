"""Claude 5.5 catalog, pricing, and structured output without forced tools."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openjarvis.core.types import Message, Role
from openjarvis.engine._stubs import ResponseFormat
from openjarvis.engine.cloud import (
    _ANTHROPIC_MODELS,
    CloudEngine,
    _anthropic_output_schema,
    estimate_cost,
)
from openjarvis.intelligence.model_catalog import BUILTIN_MODELS

NEW_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")


def _engine(text: str = "ok"):
    response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        model="m",
        stop_reason="end_turn",
    )
    client = MagicMock()
    client.messages.create.return_value = response
    engine = CloudEngine.__new__(CloudEngine)
    engine._anthropic_client = client
    return engine, client


@pytest.mark.parametrize("model_id", NEW_MODELS)
def test_new_models_are_listed_and_cataloged(model_id):
    assert model_id in _ANTHROPIC_MODELS
    spec = next(m for m in BUILTIN_MODELS if m.model_id == model_id)
    assert spec.provider == "anthropic"
    assert spec.context_length == 1_000_000
    assert spec.metadata["max_output_tokens"] == 128_000


@pytest.mark.parametrize(
    ("model_id", "prompt", "completion", "expected"),
    [
        ("claude-opus-5-5", 1_000_000, 1_000_000, 24.00),
        ("claude-sonnet-5-5", 1_000_000, 1_000_000, 12.00),
        ("claude-haiku-5-5", 100_000, 1_000_000, 0.01 + 0.50),
        # Above 100K prompt tokens Haiku 5.5 bills $0.50 / $2.50.
        ("claude-haiku-5-5", 200_000, 1_000_000, 0.10 + 2.50),
    ],
)
def test_pricing(model_id, prompt, completion, expected):
    assert estimate_cost(model_id, prompt, completion) == pytest.approx(expected)


@pytest.mark.parametrize("model_id", ["claude-opus-5-5", "claude-sonnet-5-5"])
def test_schema_output_uses_output_config_not_forced_tool(model_id):
    engine, client = _engine(text='{"answer": "42"}')
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    result = engine._generate_anthropic(
        [Message(role=Role.USER, content="Q")],
        model=model_id,
        temperature=0.0,
        max_tokens=64,
        response_format=ResponseFormat(type="json_schema", schema=schema),
    )
    sent = client.messages.create.call_args.kwargs
    assert "tool_choice" not in sent
    assert "tools" not in sent
    fmt = sent["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False
    assert json.loads(result["content"]) == {"answer": "42"}


def test_schemaless_json_offers_tool_without_forcing_it():
    engine, client = _engine()
    engine._generate_anthropic(
        [Message(role=Role.USER, content="Q")],
        model="claude-opus-5-5",
        temperature=0.0,
        max_tokens=64,
        response_format=ResponseFormat(type="json_object"),
    )
    sent = client.messages.create.call_args.kwargs
    assert "tool_choice" not in sent
    assert [t["name"] for t in sent["tools"]] == ["json_output"]


def test_older_models_keep_forced_json_tool():
    engine, client = _engine()
    engine._generate_anthropic(
        [Message(role=Role.USER, content="Q")],
        model="claude-sonnet-4-6",
        temperature=0.0,
        max_tokens=64,
        response_format=ResponseFormat(type="json_schema", schema={"type": "object"}),
    )
    sent = client.messages.create.call_args.kwargs
    assert sent["tool_choice"] == {"type": "tool", "name": "json_output"}
    assert "output_config" not in sent


def test_output_schema_closes_nested_objects_and_keeps_explicit_values():
    schema = {
        "type": "object",
        "properties": {
            "inner": {"type": "object", "properties": {"x": {"type": "number"}}},
            "free": {"type": "object", "additionalProperties": True},
            "items": {"type": "array", "items": {"type": "object"}},
        },
    }
    out = _anthropic_output_schema(schema)
    assert out["additionalProperties"] is False
    assert out["properties"]["inner"]["additionalProperties"] is False
    assert out["properties"]["free"]["additionalProperties"] is True
    assert out["properties"]["items"]["items"]["additionalProperties"] is False
    # The caller's schema is not mutated.
    assert "additionalProperties" not in schema
