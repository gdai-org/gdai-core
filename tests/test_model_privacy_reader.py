import json

import httpx
from fakes import FakeTransport, ok

from gdai_core.client import ServiceClient
from gdai_core.model_privacy import DEFAULT_MODEL_PRIVACY_POLICY, ModelPrivacyPolicy
from gdai_core.model_privacy_reader import (
    MODEL_PRIVACY_POLICY_PATH,
    ModelPrivacyPolicyReader,
)
from gdai_core.policy import RequestPolicy

STORED = ModelPrivacyPolicy.build(
    allowed_model_authors=["openai"],
    approved_hosts=["openai"],
    blocked_hosts=["deepseek"],
    zero_data_retention=True,
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def reader(responses, clock):
    transport = FakeTransport(responses)
    client = ServiceClient(
        base_url="http://credits-api",
        service="credits-api",
        policy=RequestPolicy(timeout=1.0),
        transport=transport,
    )
    return ModelPrivacyPolicyReader(client, max_age_seconds=60, clock=clock), transport


def stored_response():
    return ok(json.dumps(STORED.to_payload()))


async def test_reads_the_stored_policy_and_keeps_it_while_fresh():
    clock = Clock()
    policy_reader, transport = reader([stored_response()], clock)

    assert await policy_reader.current() == STORED
    clock.now = 59
    assert await policy_reader.current() == STORED
    assert len(transport.requests) == 1
    assert transport.requests[0].url.endswith(MODEL_PRIVACY_POLICY_PATH)


async def test_reads_again_once_the_cache_is_stale():
    clock = Clock()
    policy_reader, transport = reader([stored_response(), stored_response()], clock)

    await policy_reader.current()
    clock.now = 61
    await policy_reader.current()

    assert len(transport.requests) == 2


async def test_unreachable_store_keeps_the_last_policy_read():
    clock = Clock()
    policy_reader, _ = reader([stored_response(), httpx.ConnectError("down")], clock)

    await policy_reader.current()
    clock.now = 61

    assert await policy_reader.current() == STORED


async def test_never_read_falls_back_to_the_default_policy():
    clock = Clock()
    policy_reader, _ = reader([httpx.ConnectError("down")], clock)

    assert policy_reader.latest() == DEFAULT_MODEL_PRIVACY_POLICY
    assert await policy_reader.current() == DEFAULT_MODEL_PRIVACY_POLICY


async def test_an_invalid_stored_policy_is_ignored():
    clock = Clock()
    invalid = ok(
        json.dumps(
            {"allowed_model_authors": [], "approved_hosts": [], "blocked_hosts": []}
        )
    )
    policy_reader, _ = reader([invalid], clock)

    assert await policy_reader.current() == DEFAULT_MODEL_PRIVACY_POLICY


async def test_latest_returns_the_last_policy_without_calling_the_store():
    clock = Clock()
    policy_reader, transport = reader([stored_response()], clock)

    await policy_reader.current()

    assert policy_reader.latest() == STORED
    assert len(transport.requests) == 1
