import asyncio

import httpx

from gdai_core import transport
from gdai_core.transport import HttpxTransport, Request, shared_client


async def test_requests_in_the_same_loop_share_one_client():
    assert shared_client(True) is shared_client(True)
    assert shared_client(False) is not shared_client(True)


def test_each_event_loop_gets_its_own_client():
    async def current() -> httpx.AsyncClient:
        return shared_client(True)

    first = asyncio.run(current())
    second = asyncio.run(current())

    assert first is not second


async def test_a_closed_client_is_replaced():
    client = shared_client(True)
    await client.aclose()

    assert shared_client(True) is not client
    assert not shared_client(True).is_closed


async def test_the_default_transport_reuses_the_shared_client(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    mocked = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    def shared(follow_redirects: bool) -> httpx.AsyncClient:
        seen.append(follow_redirects)
        return mocked

    monkeypatch.setattr(transport, "shared_client", shared)
    sender = HttpxTransport()

    for _ in range(3):
        response = await sender.send(Request(method="GET", url="http://service/x"))
        assert response.status == 200

    assert seen == [True, True, True]
    assert not mocked.is_closed
