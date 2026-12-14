"""Tests for the admin /admin/faults endpoints."""

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.routing import Fault
from tests.helpers import assert_openai_error

ENDPOINT = "/admin/faults"
PRIMARY = "test-chat.primary"
PRIMARY_URL = f"{ENDPOINT}/{PRIMARY}"


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("GET", ENDPOINT, None),
        ("PUT", PRIMARY_URL, {"status_code": 503}),
        ("DELETE", PRIMARY_URL, None),
        ("DELETE", ENDPOINT, None),
    ],
)
async def test_without_admin_token_is_rejected(
    client: AsyncClient, app: FastAPI, method: str, url: str, body: dict[str, Any] | None
) -> None:
    existing = Fault(status_code=500)
    app.state.faults.set(PRIMARY, existing)

    resp = await client.request(method, url, json=body)

    error = assert_openai_error(resp, 401, "invalid_request_error")
    assert error["code"] == "invalid_api_key"
    assert app.state.faults.list() == {PRIMARY: existing}


async def test_put_on_unknown_deployment_is_not_found(
    client: AsyncClient, app: FastAPI, admin_headers: dict[str, str]
) -> None:
    resp = await client.put(f"{ENDPOINT}/nope", json={"status_code": 503}, headers=admin_headers)

    error = assert_openai_error(resp, 404, "invalid_request_error")
    assert (error["code"], error["message"]) == ("not_found", "Unknown deployment")
    assert app.state.faults.list() == {}


@pytest.mark.parametrize(
    ("body", "param"),
    [
        ({}, "status_code"),
        ({"status_code": 503, "timeout": True}, "status_code"),
        ({"status_code": 399}, "status_code"),
        ({"status_code": 600}, "status_code"),
        ({"timeout": "maybe"}, "timeout"),
        ({"status_code": 503, "delay_ms": 30_001}, "delay_ms"),
        ({"status_code": 503, "times": 0}, "times"),
        ({"status_code": 503, "after_chunks": 0}, "after_chunks"),
        ({"after_chunks": 2}, "status_code"),
        ({"status_code": 503, "timeout": True, "after_chunks": 2}, "status_code"),
    ],
)
async def test_invalid_body_names_the_offending_field(
    client: AsyncClient,
    app: FastAPI,
    admin_headers: dict[str, str],
    body: dict[str, Any],
    param: str,
) -> None:
    resp = await client.put(PRIMARY_URL, json=body, headers=admin_headers)

    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == param
    assert app.state.faults.list() == {}


async def test_put_list_and_delete(client: AsyncClient, admin_headers: dict[str, str]) -> None:
    expected = {
        "deployment": PRIMARY,
        "status_code": 503,
        "timeout": False,
        "delay_ms": 10,
        "after_chunks": None,
        "remaining_times": 3,
    }

    put = await client.put(
        PRIMARY_URL, json={"status_code": 503, "delay_ms": 10, "times": 3}, headers=admin_headers
    )
    assert (put.status_code, put.json()) == (200, expected)
    listed = await client.get(ENDPOINT, headers=admin_headers)
    assert (listed.status_code, listed.json()) == (200, {"data": [expected]})

    assert (await client.delete(PRIMARY_URL, headers=admin_headers)).status_code == 204
    again = await client.delete(PRIMARY_URL, headers=admin_headers)
    assert assert_openai_error(again, 404, "invalid_request_error")["code"] == "not_found"


async def test_delete_all_clears_every_fault(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    for name in (PRIMARY, "test-chat.secondary"):
        resp = await client.put(f"{ENDPOINT}/{name}", json={"timeout": True}, headers=admin_headers)
        assert resp.status_code == 200

    assert (await client.delete(ENDPOINT, headers=admin_headers)).status_code == 204

    assert (await client.get(ENDPOINT, headers=admin_headers)).json() == {"data": []}


@pytest.mark.parametrize("failure", [{"status_code": 503}, {"timeout": True}])
async def test_after_chunks_is_accepted_and_listed(
    client: AsyncClient, admin_headers: dict[str, str], failure: dict[str, Any]
) -> None:
    put = await client.put(PRIMARY_URL, json={**failure, "after_chunks": 2}, headers=admin_headers)

    assert (put.status_code, put.json()["after_chunks"]) == (200, 2)
    listed = await client.get(ENDPOINT, headers=admin_headers)
    assert listed.json()["data"] == [put.json()]
