"""OpenAI-compatible wire schemas."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import NO_CONTROL_CHARACTERS


class ModelObject(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int
    owned_by: str = "gateway"


class ModelList(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelObject]


class ChatMessage(BaseModel):
    """A chat message; unknown fields (tool_call_id, tool_calls, ...) pass through."""

    model_config = ConfigDict(extra="allow")

    role: Literal["system", "user", "assistant", "tool", "developer"]
    content: str | list[dict[str, Any]] | None
    name: str | None = None


class StreamOptions(BaseModel):
    include_usage: bool = False


class ChatCompletionRequest(BaseModel):
    """Client request body; fields outside the supported set are dropped."""

    model_config = ConfigDict(extra="ignore")

    model: Annotated[str, Field(min_length=1), NO_CONTROL_CHARACTERS]
    messages: list[ChatMessage] = Field(min_length=1)
    # A sampling parameter, not money, so float is correct here.
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1)
    stream: bool = False
    stream_options: StreamOptions | None = None

    def to_upstream_payload(self) -> dict[str, Any]:
        """Build the upstream body from supported fields only, without "model".

        The caller sets "model" to the resolved deployment. Messages are dumped
        exactly as the client sent them (exclude_unset), so pass-through fields
        and explicit nulls such as an assistant tool-call ``content: null`` survive.
        """
        payload: dict[str, Any] = {
            "messages": [m.model_dump(exclude_unset=True) for m in self.messages],
            "stream": self.stream,
        }
        optional: dict[str, Any] = {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream_options": self.stream_options.model_dump() if self.stream_options else None,
        }
        payload.update({key: value for key, value in optional.items() if value is not None})
        return payload


class Usage(BaseModel):
    model_config = ConfigDict(extra="allow")

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatCompletionChoice(BaseModel):
    model_config = ConfigDict(extra="allow")

    index: int
    message: ChatMessage
    finish_reason: str | None


class ChatCompletionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    object: str
    created: int
    model: str
    choices: list[ChatCompletionChoice] = Field(min_length=1)
    usage: Usage | None = None
