"""Smoke tests for gateway-side fallback on POST /v1/chat/completions."""

from collections.abc import Iterator

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient

from tests.conftest import TEST_UPSTREAM_BASE_URL
from tests.helpers import CreateApiKey, assert_openai_error
from tests.test_chat_completions import UPSTREAM_COMPLETION, VALID_REQUEST

ENDPOINT = "/v1/chat/completions"
MODEL_IDS = {
    "primary": "vendor-a/model-1",
    "secondary": "vendor-b/model-2",
    "tertiary": "vendor-c/model-3",
}


@pytest.fixture
def upstream() -> Iterator[dict[str, respx.Route]]:
    """One mocked upstream route per deployment, matched on the body's "model" field."""
    with respx.mock(base_url=TEST_UPSTREAM_BASE_URL, assert_all_called=False) as router:
        yield {
            name: router.post("/chat/completions", json__model=model_id, name=name)
            for name, model_id in MODEL_IDS.items()
        }


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


async def test_retryable_error_falls_back_to_secondary(
    client: AsyncClient, auth_headers: dict[str, str], upstream: dict[str, respx.Route]
) -> None:
    upstream["primary"].mock(return_value=httpx.Response(503))
    upstream["secondary"].mock(return_value=httpx.Response(200, json=UPSTREAM_COMPLETION))

    resp = await client.post(ENDPOINT, json=VALID_REQUEST, headers=auth_headers)

    assert resp.status_code == 200
    assert resp.headers["X-Gateway-Deployment"] == "test-chat.secondary"
    assert resp.headers["X-Gateway-Attempts"] == "2"
    assert upstream["primary"].call_count == 1
    assert upstream["secondary"].call_count == 1
    assert not upstream["tertiary"].called


async def test_non_retryable_error_stops_routing(
    client: AsyncClient, auth_headers: dict[str, str], upstream: dict[str, respx.Route]
) -> None:
    error_body = {"error": {"message": "bad request", "type": "invalid_request_error"}}
    upstream["primary"].mock(return_value=httpx.Response(400, json=error_body))

    resp = await client.post(ENDPOINT, json=VALID_REQUEST, headers=auth_headers)

    assert_openai_error(resp, 400, "invalid_request_error")
    assert resp.headers["X-Gateway-Attempts"] == "1"
    assert upstream["primary"].call_count == 1
    assert not upstream["secondary"].called
    assert not upstream["tertiary"].called
