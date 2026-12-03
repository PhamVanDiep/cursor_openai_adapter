from __future__ import annotations

import json
import re
from typing import Any, Literal

from jsonschema import SchemaError, ValidationError, validators
from pydantic import BaseModel, Field, model_validator
from referencing import Registry
from referencing.exceptions import Unresolvable


class ProtocolError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status: int = 400,
        code: str = "invalid_request",
        param: str | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.param = param

    def payload(self) -> dict:
        return {
            "error": {
                "message": str(self),
                "type": "server_error" if self.status >= 500 else "invalid_request_error",
                "param": self.param,
                "code": self.code,
            }
        }


class TextPart(BaseModel):
    type: Literal["text"]
    text: str


class Message(BaseModel):
    role: Literal["system", "developer", "user", "assistant"]
    content: str | list[TextPart]
    name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    function_call: dict[str, Any] | None = None

    def as_prompt_message(self) -> dict[str, str]:
        content = (
            self.content if isinstance(self.content, str) else "\n".join(part.text for part in self.content)
        )
        message = {"role": self.role, "content": content}
        if self.name:
            message["name"] = self.name
        return message


class SchemaSpec(BaseModel):
    name: str
    schema_: dict[str, Any] = Field(alias="schema")
    strict: bool | None = None

    @model_validator(mode="after")
    def validate_schema(self) -> SchemaSpec:
        try:
            validators.validator_for(self.schema_).check_schema(self.schema_)
        except SchemaError as exc:
            raise ValueError("Invalid JSON Schema") from exc
        # A localhost client must not make schema validation fetch remote resources.
        pending = [self.schema_]
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                if any(
                    isinstance(node.get(field), str) and not node[field].startswith("#")
                    for field in ("$ref", "$dynamicRef", "$recursiveRef")
                ):
                    raise ValueError("Only local JSON Schema references are supported")
                pending.extend(node.values())
            elif isinstance(node, list):
                pending.extend(node)
        return self


class ResponseFormat(BaseModel):
    type: Literal["text", "json_object", "json_schema"] = "text"
    json_schema: SchemaSpec | None = None

    @model_validator(mode="after")
    def require_schema(self) -> ResponseFormat:
        if self.type == "json_schema" and self.json_schema is None:
            raise ValueError("json_schema is required for this response format")
        return self


class StreamOptions(BaseModel):
    include_usage: bool = False


class ChatRequest(BaseModel):
    model: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    stream: bool = False
    stream_options: StreamOptions | None = None
    response_format: ResponseFormat | None = None
    n: Literal[1] = 1
    stop: str | list[str] | None = None
    max_tokens: int | None = Field(default=None, ge=1)
    max_completion_tokens: int | None = Field(default=None, ge=1)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None
    functions: list[dict[str, Any]] | None = None
    function_call: str | dict[str, Any] | None = None
    modalities: list[Literal["text"]] | None = None

    @model_validator(mode="after")
    def validate_request(self) -> ChatRequest:
        if not self.model.strip():
            raise ValueError("model must not be blank")
        if not any(message.role == "user" for message in self.messages):
            raise ValueError("At least one user message is required")
        if (
            self.tools
            or self.functions
            or self.tool_choice not in (None, "none", "auto")
            or self.function_call not in (None, "none", "auto")
            or any(message.tool_calls or message.function_call for message in self.messages)
        ):
            raise ValueError("Function calling is not supported by this adapter")
        if len(self.stop_sequences) > 4 or any(not text for text in self.stop_sequences):
            raise ValueError("stop accepts up to four non-empty strings")
        if self.structured and self.stop_sequences:
            raise ValueError("stop cannot be combined with structured output")
        return self

    @property
    def stop_sequences(self) -> list[str]:
        return [self.stop] if isinstance(self.stop, str) else self.stop or []

    @property
    def structured(self) -> bool:
        return self.response_format is not None and self.response_format.type != "text"

    @property
    def buffered(self) -> bool:
        return self.structured or bool(self.stop_sequences)

    def prompt(self) -> str:
        instructions = [
            "Act as a text completion service. Answer the last user message, using earlier messages as context.",
            "Honor the system and developer messages in order of precedence. Reply with the requested content only.",
            "Do not invoke tools or refer to a local workspace.",
        ]
        budget = self.max_completion_tokens or self.max_tokens
        if budget is not None:
            instructions.append(f"Keep the answer within approximately {budget} output tokens.")
        if self.structured:
            instructions.append("Return a single valid JSON object. Do not add Markdown or commentary.")
        if self.response_format and self.response_format.type == "json_schema":
            schema = self.response_format.json_schema.schema_
            instructions.append("The JSON must match this schema: " + json.dumps(schema, ensure_ascii=False))
        conversation = [message.as_prompt_message() for message in self.messages]
        return (
            "\n".join(instructions)
            + "\n\nConversation as JSON:\n"
            + json.dumps(conversation, ensure_ascii=False)
        )

    def format(self, text: str) -> str:
        if self.stop_sequences:
            ends = [text.find(stop) for stop in self.stop_sequences if stop in text]
            if ends:
                text = text[: min(ends)]
        if not self.structured:
            return text

        stripped = text.strip()
        fence = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", stripped, flags=re.IGNORECASE | re.DOTALL)
        if fence:
            stripped = fence.group(1)
        try:
            value = json.loads(stripped)
            if not isinstance(value, dict):
                raise TypeError("Expected a JSON object")
            response_format = self.response_format
            if response_format and response_format.type == "json_schema":
                schema = response_format.json_schema.schema_
                validators.validator_for(schema)(schema, registry=Registry()).validate(value)
            return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError, ValidationError, Unresolvable, RecursionError) as exc:
            raise ProtocolError(
                "Cursor returned content that did not match the requested JSON format.",
                status=502,
                code="invalid_response_format",
            ) from exc
