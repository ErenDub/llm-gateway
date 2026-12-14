"""Control characters in user input are a 400; they must never reach Postgres."""

import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient

from tests.helpers import CreateApiKey, assert_openai_error

MESSAGE = "contains invalid control characters"
C0_REJECTED = [chr(code) for code in range(32) if chr(code) not in "\t\n\r"]


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


@pytest.mark.parametrize("char", C0_REJECTED, ids=lambda char: f"0x{ord(char):02x}")
async def test_key_name_with_control_character_is_rejected(
    client: AsyncClient, admin_headers: dict[str, str], char: str
) -> None:
    resp = await client.post("/admin/keys", json={"name": f"a{char}b"}, headers=admin_headers)

    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == "name"
    assert error["message"] == f"name: {MESSAGE}"


@pytest.mark.parametrize("char", ["\t", "\n", "\r"], ids=["tab", "newline", "return"])
async def test_key_name_keeps_allowed_whitespace(
    client: AsyncClient, admin_headers: dict[str, str], char: str
) -> None:
    resp = await client.post("/admin/keys", json={"name": f"a{char}b"}, headers=admin_headers)

    assert resp.status_code == 201
    assert resp.json()["name"] == f"a{char}b"


@pytest.mark.parametrize("path", ["/admin/requests", "/admin/usage", "/admin/usage/providers"])
async def test_model_filter_with_nul_is_rejected(
    client: AsyncClient, admin_headers: dict[str, str], path: str
) -> None:
    resp = await client.get(f"{path}?model=%00", headers=admin_headers)

    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == "model"
    assert error["message"] == f"model: {MESSAGE}"


@pytest.mark.parametrize("stream", [False, True])
async def test_chat_model_with_nul_is_rejected(
    client: AsyncClient,
    auth_headers: dict[str, str],
    respx_mock: respx.MockRouter,
    stream: bool,
) -> None:
    body = {
        "model": "fast\x00chat",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": stream,
    }

    resp = await client.post("/v1/chat/completions", json=body, headers=auth_headers)

    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == "model"
    assert error["message"] == f"model: {MESSAGE}"
    assert not respx_mock.calls


async def test_key_name_is_still_stripped(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await client.post("/admin/keys", json={"name": "  a b  "}, headers=admin_headers)

    assert resp.json()["name"] == "a b"
