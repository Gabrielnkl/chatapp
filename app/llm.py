import json
from typing import AsyncGenerator, Type, TypeVar

import anthropic
from pydantic import BaseModel

from app.observability.costs import compute_cost

client = anthropic.AsyncAnthropic()

T = TypeVar("T", bound=BaseModel)


UNSUPPORTED_KEYS = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
}

def patch(node: dict) -> dict:
    if node.get("type") == "object":
        node.setdefault("additionalProperties", False)

    for key in UNSUPPORTED_KEYS:
        node.pop(key, None)

    for value in node.values():
        if isinstance(value, dict):
            patch(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    patch(item)

    return node

def _strict_schema(schema: Type[BaseModel]) -> dict:
    raw = schema.model_json_schema()
    return patch(raw)

async def call_structured(
    system: str,
    user: str,
    schema: Type[T],
    model: str = "claude-sonnet-4-5",
) -> T:
    sanitized = _strict_schema(schema)
    print("SENDING:")
    print(json.dumps(sanitized, indent=2))
    response = await client.beta.messages.create(
        model=model,
        temperature=0,
        max_tokens=1024,
        betas=["structured-outputs-2025-11-13"],
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format={
            "type": "json_schema",
            "schema": sanitized,
        },
    )

    text = next(
        block.text
        for block in response.content
        if block.type == "text"
    )

    data = json.loads(text)

    return schema.model_validate(data)


async def stream_text(system: str, user: str, model: str = "claude-sonnet-4-5") -> AsyncGenerator[str, None]:
    async with client.messages.stream(
        model=model,
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": user}],
    ) as stream:
        async for text in stream.text_stream:
            yield text
        usage = await stream.get_final_message()
        compute_cost(model, usage.usage.input_tokens, usage.usage.output_tokens)