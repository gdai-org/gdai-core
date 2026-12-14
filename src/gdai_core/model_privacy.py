from enum import StrEnum
from typing import Any

ALLOWED_MODEL_AUTHORS: tuple[str, ...] = (
    "anthropic",
    "openai",
    "google",
    "deepseek",
    "qwen",
    "moonshotai",
    "z-ai",
    "minimax",
)
APPROVED_HOSTS: tuple[str, ...] = (
    "anthropic",
    "openai",
    "google-vertex",
    "together",
    "fireworks",
    "deepinfra",
)
BLOCKED_HOSTS: tuple[str, ...] = (
    "deepseek",
    "moonshotai",
    "alibaba",
    "z-ai",
    "minimax",
)

AUTO_ROUTER_MODEL = "openrouter/auto"
AUTO_ROUTER_PLUGIN_ID = "auto-router"
FREE_MODEL_SUFFIX = ":free"
MODEL_ID_SEPARATOR = "/"
LATEST_ALIAS_PREFIX = "~"
HOST_TAG_SEPARATOR = "/"
ANY_MODEL_PATTERN = "*"
DENY_DATA_COLLECTION = "deny"


class PolicyViolation(StrEnum):
    INVALID_ID = "invalid_id"
    FREE_MODEL = "free_model"
    AUTHOR_NOT_ALLOWED = "author_not_allowed"


class ModelOutsidePolicy(ValueError):
    def __init__(self, model_id: str, violation: PolicyViolation) -> None:
        super().__init__(
            f"model {model_id!r} is outside the AI privacy policy: {violation.value}"
        )
        self.model_id = model_id
        self.violation = violation


def model_author(model_id: str) -> str | None:
    author, separator, name = model_id.partition(MODEL_ID_SEPARATOR)
    if not separator or not author or not name:
        return None
    return author.removeprefix(LATEST_ALIAS_PREFIX)


def is_free_model(model_id: str) -> bool:
    return model_id.endswith(FREE_MODEL_SUFFIX)


def policy_violation(model_id: str) -> PolicyViolation | None:
    author = model_author(model_id)
    if author is None:
        return PolicyViolation.INVALID_ID
    if is_free_model(model_id):
        return PolicyViolation.FREE_MODEL
    if author not in ALLOWED_MODEL_AUTHORS:
        return PolicyViolation.AUTHOR_NOT_ALLOWED
    return None


def is_allowed_model(model_id: str) -> bool:
    return policy_violation(model_id) is None


def ensure_allowed_model(model_id: str) -> None:
    violation = policy_violation(model_id)
    if violation is not None:
        raise ModelOutsidePolicy(model_id, violation)


def host_of(endpoint_tag: str) -> str:
    return endpoint_tag.split(HOST_TAG_SEPARATOR, 1)[0].strip().lower()


def is_approved_host(endpoint_tag: str) -> bool:
    host = host_of(endpoint_tag)
    return host in APPROVED_HOSTS and host not in BLOCKED_HOSTS


def approved_hosts_among(endpoint_tags: list[str]) -> list[str]:
    hosts = {host_of(tag) for tag in endpoint_tags if is_approved_host(tag)}
    return [host for host in APPROVED_HOSTS if host in hosts]


def provider_preferences(*, zero_data_retention: bool = False) -> dict[str, Any]:
    preferences: dict[str, Any] = {
        "data_collection": DENY_DATA_COLLECTION,
        "only": list(APPROVED_HOSTS),
        "ignore": list(BLOCKED_HOSTS),
        "allow_fallbacks": True,
    }
    if zero_data_retention:
        preferences["zdr"] = True
    return preferences


def auto_router_patterns() -> list[str]:
    return [
        f"{author}{MODEL_ID_SEPARATOR}{ANY_MODEL_PATTERN}"
        for author in ALLOWED_MODEL_AUTHORS
    ]


def auto_router_plugin(allowed_models: list[str] | None = None) -> dict[str, Any]:
    if allowed_models:
        for model_id in allowed_models:
            ensure_allowed_model(model_id)
    return {
        "id": AUTO_ROUTER_PLUGIN_ID,
        "allowed_models": list(allowed_models)
        if allowed_models
        else auto_router_patterns(),
    }
