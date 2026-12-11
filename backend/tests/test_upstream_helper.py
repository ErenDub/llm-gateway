"""Self-tests for the mock_chat_upstream respx helper."""

import httpx
import pytest
import respx

from tests.upstream import UPSTREAM_CHAT_URL, mock_chat_upstream, ok_response


async def _post(model: str) -> httpx.Response:
    async with httpx.AsyncClient() as client:
        return await client.post(UPSTREAM_CHAT_URL, json={"model": model, "messages": []})


async def test_routes_each_model_to_its_outcome(respx_mock: respx.MockRouter) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {
            "good": ok_response(content="yo", prompt_tokens=3, completion_tokens=2),
            "busy": httpx.Response(503, text="overloaded"),
            "slow": httpx.ReadTimeout,
            "flaky": [httpx.ConnectError, ok_response()],
        },
    )

    resp = await _post("good")
    assert resp.json()["choices"][0]["message"]["content"] == "yo"
    assert resp.json()["usage"] == {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}
    assert (await _post("good")).status_code == 200
    assert (await _post("busy")).text == "overloaded"
    with pytest.raises(httpx.ReadTimeout):
        await _post("slow")
    with pytest.raises(httpx.ConnectError):
        await _post("flaky")
    assert (await _post("flaky")).status_code == 200

    assert upstream.calls_for("good") == 2
    assert upstream.calls_for("flaky") == 2
    assert upstream.calls_for("missing") == 0
    assert upstream.payloads_for("busy") == [{"model": "busy", "messages": []}]
    assert len(upstream.payloads) == 6


async def test_unscripted_model_fails_loudly(respx_mock: respx.MockRouter) -> None:
    mock_chat_upstream(respx_mock, {"once": [httpx.LocalProtocolError]})

    with pytest.raises(httpx.LocalProtocolError):
        await _post("once")
    with pytest.raises(pytest.fail.Exception, match="'once'"):
        await _post("once")
    with pytest.raises(pytest.fail.Exception, match="'other'"):
        await _post("other")
