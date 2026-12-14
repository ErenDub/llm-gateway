"""The gateway driven through the official ``openai`` SDK."""

import uuid
from datetime import UTC, datetime

import httpx
import openai
import pytest
import respx
from fastapi import FastAPI
from openai.types import Model
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionChunk,
    ChatCompletionMessageParam,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.routing import Fault, FaultInjector
from tests.fakes import make_stream
from tests.helpers import CreateApiKey
from tests.upstream import Outcome, mock_chat_upstream, ok_response, sse_response

ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
TERTIARY = "vendor-c/model-3"
TEXTS = ["Hel", "lo ", "world"]
MESSAGES: list[ChatCompletionMessageParam] = [{"role": "user", "content": "hi"}]


# --- models ----------------------------------------------------------------------


async def test_list_returns_alias_models(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    models = await sdk.models.list()

    assert all(isinstance(model, Model) for model in models.data)
    assert [model.id for model in models.data] == [ALIAS, "test-single"]
    # respx patches the network transports only; the ASGI transport must bypass it.
    assert respx_mock.calls.call_count == 0


async def test_retrieve_known_model(sdk: openai.AsyncOpenAI) -> None:
    model = await sdk.models.retrieve(ALIAS)

    assert isinstance(model, Model)
    assert model.id == ALIAS


async def test_retrieve_unknown_model_raises_not_found(sdk: openai.AsyncOpenAI) -> None:
    with pytest.raises(openai.NotFoundError) as caught:
        await sdk.models.retrieve("nope")

    assert caught.value.code == "model_not_found"


# --- non-streaming chat ----------------------------------------------------------


async def test_create_returns_typed_completion(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {PRIMARY: ok_response(content="hello", prompt_tokens=12, completion_tokens=7)},
    )

    completion = await sdk.chat.completions.create(
        model=ALIAS, messages=MESSAGES, temperature=0.2, max_tokens=50
    )

    assert isinstance(completion, ChatCompletion)
    # The SDK builds responses leniently; re-validate to catch missing or mistyped fields.
    ChatCompletion.model_validate(completion.model_dump())
    assert completion.model == ALIAS
    assert completion.choices[0].message.content == "hello"
    assert completion.usage is not None
    assert completion.usage.prompt_tokens == 12
    assert completion.usage.completion_tokens == 7

    [payload] = upstream.payloads
    assert payload["model"] == PRIMARY
    assert payload["temperature"] == 0.2
    assert payload["max_tokens"] == 50


async def test_raw_response_exposes_gateway_headers(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: ok_response(content="hello")})

    raw = await sdk.chat.completions.with_raw_response.create(model=ALIAS, messages=MESSAGES)

    assert raw.headers["X-Gateway-Deployment"] == "test-chat.primary"
    assert raw.headers["X-Gateway-Attempts"] == "1"
    assert uuid.UUID(raw.headers["X-Request-Id"]).version == 4
    completion = raw.parse()
    assert isinstance(completion, ChatCompletion)
    assert completion.choices[0].message.content == "hello"


async def test_fallback_is_transparent(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {PRIMARY: httpx.Response(503), SECONDARY: ok_response(content="hello")},
    )

    raw = await sdk.chat.completions.with_raw_response.create(model=ALIAS, messages=MESSAGES)

    assert raw.headers["X-Gateway-Deployment"] == "test-chat.secondary"
    assert raw.headers["X-Gateway-Attempts"] == "2"
    completion = raw.parse()
    assert completion.model == ALIAS
    assert completion.choices[0].message.content == "hello"
    assert [payload["model"] for payload in upstream.payloads] == [PRIMARY, SECONDARY]


async def test_unsupported_params_are_accepted_but_not_forwarded(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: ok_response()})

    await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, top_p=0.9, user="x")

    [payload] = upstream.payloads
    assert set(payload) == {"model", "messages", "stream"}


async def test_null_content_is_returned_as_none(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: ok_response(content=None)})

    completion = await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES)

    assert completion.choices[0].message.content is None


# --- streaming chat --------------------------------------------------------------


def _ok_stream() -> httpx.Response:
    return sse_response(make_stream(TEXTS, usage=(11, 7)))


def _deltas(chunks: list[ChatCompletionChunk]) -> list[str]:
    """Non-empty delta contents, in arrival order."""
    return [c.delta.content for chunk in chunks for c in chunk.choices if c.delta.content]


def _finish_reasons(chunks: list[ChatCompletionChunk]) -> list[str | None]:
    return [c.finish_reason for chunk in chunks for c in chunk.choices]


async def test_stream_yields_alias_chunks_with_all_content(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    stream = await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, stream=True)
    chunks = [chunk async for chunk in stream]

    assert all(isinstance(chunk, ChatCompletionChunk) for chunk in chunks)
    assert {chunk.model for chunk in chunks} == {ALIAS}
    # The first token is held back until the upstream is known to work; it must not be lost.
    assert _deltas(chunks) == TEXTS


async def test_stream_is_terminated_by_done(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    # The SDK also ends iteration quietly if [DONE] is missing, so check the raw lines.
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    async with sdk.chat.completions.with_streaming_response.create(
        model=ALIAS, messages=MESSAGES, stream=True
    ) as response:
        lines = [line async for line in response.iter_lines() if line]

    assert lines[-1] == "data: [DONE]"


async def test_stream_with_include_usage_reports_usage_once(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    stream = await sdk.chat.completions.create(
        model=ALIAS, messages=MESSAGES, stream=True, stream_options={"include_usage": True}
    )
    chunks = [chunk async for chunk in stream]

    [usage_chunk] = [chunk for chunk in chunks if chunk.usage is not None]
    assert usage_chunk is chunks[-1]
    assert usage_chunk.choices == []
    assert usage_chunk.usage is not None
    assert (usage_chunk.usage.prompt_tokens, usage_chunk.usage.completion_tokens) == (11, 7)


async def test_stream_without_stream_options_has_finish_reason_but_no_usage(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    stream = await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, stream=True)
    chunks = [chunk async for chunk in stream]

    assert all(chunk.usage is None for chunk in chunks)
    assert _finish_reasons(chunks)[-1] == "stop"


async def test_stream_falls_back_when_primary_fails_on_open(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock, {PRIMARY: httpx.Response(503), SECONDARY: _ok_stream()}
    )

    async with sdk.chat.completions.with_streaming_response.create(
        model=ALIAS, messages=MESSAGES, stream=True
    ) as response:
        assert response.headers["X-Gateway-Deployment"] == "test-chat.secondary"
        assert response.headers["X-Gateway-Attempts"] == "2"
        chunks = [chunk async for chunk in await response.parse()]

    assert _deltas(chunks) == TEXTS
    assert [payload["model"] for payload in upstream.payloads] == [PRIMARY, SECONDARY]


@pytest.mark.parametrize(
    ("upstream_status", "error_class", "code"),
    [
        pytest.param(429, openai.RateLimitError, None, id="429"),
        pytest.param(503, openai.InternalServerError, "upstream_unavailable", id="503"),
    ],
)
async def test_stream_raises_status_error_when_every_deployment_fails(
    sdk: openai.AsyncOpenAI,
    respx_mock: respx.MockRouter,
    upstream_status: int,
    error_class: type[openai.APIStatusError],
    code: str | None,
) -> None:
    failure = httpx.Response(upstream_status)
    upstream = mock_chat_upstream(
        respx_mock, {PRIMARY: failure, SECONDARY: failure, TERTIARY: failure}
    )

    # create() itself raises: no stream object, hence no chunk, ever reaches the caller.
    with pytest.raises(error_class) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, stream=True)

    assert caught.value.status_code == upstream_status
    assert caught.value.code == code
    assert caught.value.response.headers["content-type"].startswith("application/json")
    assert len(upstream.payloads) == 3


async def test_commit16_policy_mid_stream_error_ends_stream_without_exception(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    """Current policy, to be refined: a mid-stream failure silently truncates the stream.

    The caller's only hint is that no chunk carries a finish_reason. There is no fallback,
    because output has already reached the client.
    """
    content = make_stream(TEXTS)[: len(TEXTS)]
    error = {"error": {"code": 503, "message": "upstream said 503"}}
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: sse_response([*content, error])})

    stream = await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, stream=True)
    chunks = [chunk async for chunk in stream]

    assert _deltas(chunks) == TEXTS
    assert set(_finish_reasons(chunks)) == {None}
    assert len(upstream.payloads) == 1


# --- error mapping ---------------------------------------------------------------


def _error_message(
    err: openai.APIStatusError, status: int, code: str | None, param: str | None = None
) -> str:
    """Check status, code and param; return the message from the OpenAI error body.

    ``err.message`` is the SDK's "Error code: N - {...}" summary; the gateway's own message
    is in ``err.body``.
    """
    assert (err.status_code, err.code, err.param) == (status, code, param)
    assert err.message.startswith(f"Error code: {status}")
    assert isinstance(err.body, dict)
    message = err.body["message"]
    assert isinstance(message, str)
    return message


async def test_wrong_key_raises_authentication_error(sdk: openai.AsyncOpenAI) -> None:
    client = sdk.with_options(api_key="gw_wrong" + "0" * 32)

    with pytest.raises(openai.AuthenticationError) as caught:
        await client.chat.completions.create(model=ALIAS, messages=MESSAGES)

    message = _error_message(caught.value, 401, "invalid_api_key")
    assert message == "Incorrect API key provided."


async def test_revoked_key_raises_authentication_error(
    sdk: openai.AsyncOpenAI, create_api_key: CreateApiKey, db_session: AsyncSession
) -> None:
    key, plain = await create_api_key("revoked")
    key.revoked_at = datetime.now(UTC)
    await db_session.commit()

    with pytest.raises(openai.AuthenticationError) as caught:
        await sdk.with_options(api_key=plain).chat.completions.create(
            model=ALIAS, messages=MESSAGES
        )

    _error_message(caught.value, 401, "invalid_api_key")


async def test_unknown_model_raises_not_found(sdk: openai.AsyncOpenAI) -> None:
    with pytest.raises(openai.NotFoundError) as caught:
        await sdk.chat.completions.create(model="nope", messages=MESSAGES)

    message = _error_message(caught.value, 404, "model_not_found", "model")
    assert "'nope'" in message


async def test_empty_messages_raises_bad_request(sdk: openai.AsyncOpenAI) -> None:
    with pytest.raises(openai.BadRequestError) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=[])

    assert "messages" in _error_message(caught.value, 400, None, "messages")


async def test_out_of_range_temperature_raises_bad_request(sdk: openai.AsyncOpenAI) -> None:
    with pytest.raises(openai.BadRequestError) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES, temperature=3)

    assert "temperature" in _error_message(caught.value, 400, None, "temperature")


async def test_upstream_400_raises_bad_request_with_alias_in_message(
    sdk: openai.AsyncOpenAI, respx_mock: respx.MockRouter
) -> None:
    body = {"error": {"message": f"{PRIMARY} has a context limit", "code": 400}}
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: httpx.Response(400, json=body)})

    with pytest.raises(openai.BadRequestError) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES)

    assert _error_message(caught.value, 400, None) == f"{ALIAS} has a context limit"
    assert PRIMARY not in caught.value.message
    assert len(upstream.payloads) == 1


@pytest.mark.parametrize(
    ("upstream_status", "code"),
    [
        pytest.param(401, "upstream_auth_error", id="401"),
        pytest.param(402, "upstream_insufficient_credits", id="402"),
    ],
)
async def test_gateway_account_problem_is_a_server_error(
    sdk: openai.AsyncOpenAI,
    respx_mock: respx.MockRouter,
    upstream_status: int,
    code: str,
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: httpx.Response(upstream_status)})

    # InternalServerError, not AuthenticationError: the client's own key is fine.
    with pytest.raises(openai.InternalServerError) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES)

    _error_message(caught.value, 502, code)
    assert len(upstream.payloads) == 1


@pytest.mark.parametrize(
    ("failure", "error_class", "status", "code"),
    [
        pytest.param(httpx.Response(429), openai.RateLimitError, 429, None, id="429"),
        pytest.param(
            httpx.ReadTimeout, openai.InternalServerError, 504, "upstream_timeout", id="timeout"
        ),
    ],
)
async def test_exhausted_fallbacks_raise_status_error(
    sdk: openai.AsyncOpenAI,
    respx_mock: respx.MockRouter,
    failure: Outcome,
    error_class: type[openai.APIStatusError],
    status: int,
    code: str | None,
) -> None:
    upstream = mock_chat_upstream(
        respx_mock, {PRIMARY: failure, SECONDARY: failure, TERTIARY: failure}
    )

    with pytest.raises(error_class) as caught:
        await sdk.chat.completions.create(model=ALIAS, messages=MESSAGES)

    _error_message(caught.value, status, code)
    assert len(upstream.payloads) == 3


async def test_injected_fault_on_primary_is_served_by_secondary(
    sdk: openai.AsyncOpenAI, app: FastAPI, respx_mock: respx.MockRouter
) -> None:
    faults: FaultInjector = app.state.faults
    faults.set("test-chat.primary", Fault(status_code=503))
    upstream = mock_chat_upstream(respx_mock, {SECONDARY: ok_response(content="hello")})

    raw = await sdk.chat.completions.with_raw_response.create(model=ALIAS, messages=MESSAGES)

    assert raw.headers["X-Gateway-Deployment"] == "test-chat.secondary"
    assert raw.headers["X-Gateway-Attempts"] == "2"
    assert raw.parse().choices[0].message.content == "hello"
    assert [payload["model"] for payload in upstream.payloads] == [SECONDARY]
