import asyncio
import logging
import time
from collections.abc import Callable

from gdai_core.client import ServiceClient
from gdai_core.errors import ServiceError
from gdai_core.model_privacy import (
    DEFAULT_MODEL_PRIVACY_POLICY,
    InvalidModelPrivacyPolicy,
    ModelPrivacyPolicy,
)

logger = logging.getLogger(__name__)

MODEL_PRIVACY_POLICY_PATH = "/v1/model-privacy-policy"
DEFAULT_MAX_AGE_SECONDS = 60.0


class ModelPrivacyPolicyReader:
    def __init__(
        self,
        client: ServiceClient,
        *,
        max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._max_age_seconds = max_age_seconds
        self._clock = clock
        self._policy = DEFAULT_MODEL_PRIVACY_POLICY
        self._read_at: float | None = None
        self._lock = asyncio.Lock()

    def latest(self) -> ModelPrivacyPolicy:
        return self._policy

    async def current(self) -> ModelPrivacyPolicy:
        if self._is_fresh():
            return self._policy
        async with self._lock:
            if not self._is_fresh():
                await self._refresh()
        return self._policy

    def _is_fresh(self) -> bool:
        return (
            self._read_at is not None
            and self._clock() - self._read_at < self._max_age_seconds
        )

    async def _refresh(self) -> None:
        try:
            response = await self._client.get(
                MODEL_PRIVACY_POLICY_PATH, operation="get_model_privacy_policy"
            )
            self._policy = ModelPrivacyPolicy.from_payload(response.body)
        except (ServiceError, InvalidModelPrivacyPolicy) as exc:
            logger.warning(
                "model privacy policy unreadable, keeping the last one: %s", exc
            )
        self._read_at = self._clock()
