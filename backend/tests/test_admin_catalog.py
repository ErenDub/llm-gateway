"""Tests for the admin GET /admin/catalog endpoint."""

from httpx import AsyncClient

from tests.helpers import assert_openai_error


async def test_without_admin_token_is_rejected(client: AsyncClient) -> None:
    resp = await client.get("/admin/catalog")

    error = assert_openai_error(resp, 401, "invalid_request_error")
    assert error["code"] == "invalid_api_key"


async def test_returns_aliases_with_deployments_in_fallback_order(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await client.get("/admin/catalog", headers=admin_headers)

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert [a["name"] for a in data] == ["test-chat", "test-single"]
    assert data[0]["description"] == "Test alias with two fallbacks"
    assert [d["name"] for d in data[0]["deployments"]] == [
        "test-chat.primary",
        "test-chat.secondary",
        "test-chat.tertiary",
    ]
    assert [d["name"] for d in data[1]["deployments"]] == ["test-single.only"]


async def test_deployment_fields_and_prices_are_strings(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await client.get("/admin/catalog", headers=admin_headers)

    primary = resp.json()["data"][0]["deployments"][0]
    assert primary == {
        "name": "test-chat.primary",
        "provider": "kodikrouter",
        "model_id": "vendor-a/model-1",
        "input_price_per_1m": "1.00",
        "output_price_per_1m": "2.00",
    }
    assert '"input_price_per_1m":"1.00"' in resp.text
    for alias in resp.json()["data"]:
        for deployment in alias["deployments"]:
            assert isinstance(deployment["input_price_per_1m"], str)
            assert isinstance(deployment["output_price_per_1m"], str)
