import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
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
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

ALLOWED_MODEL_AUTHORS_FIELD = "allowed_model_authors"
APPROVED_HOSTS_FIELD = "approved_hosts"
BLOCKED_HOSTS_FIELD = "blocked_hosts"
ZERO_DATA_RETENTION_FIELD = "zero_data_retention"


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


class InvalidModelPrivacyPolicy(ValueError):
    pass


def _slugs(values: Any, field: str) -> tuple[str, ...]:
    if isinstance(values, str) or not isinstance(values, Iterable):
        raise InvalidModelPrivacyPolicy(f"{field} must be a list of slugs")
    slugs: list[str] = []
    for value in values:
        slug = str(value).strip().lower()
        if not SLUG_PATTERN.match(slug):
            raise InvalidModelPrivacyPolicy(f"{field} has an invalid slug: {value!r}")
        if slug not in slugs:
            slugs.append(slug)
    return tuple(slugs)


@dataclass(frozen=True)
class ModelPrivacyPolicy:
    allowed_model_authors: tuple[str, ...]
    approved_hosts: tuple[str, ...]
    blocked_hosts: tuple[str, ...]
    zero_data_retention: bool = False

    @classmethod
    def build(
        cls,
        *,
        allowed_model_authors: Iterable[Any],
        approved_hosts: Iterable[Any],
        blocked_hosts: Iterable[Any],
        zero_data_retention: bool = False,
    ) -> "ModelPrivacyPolicy":
        policy = cls(
            allowed_model_authors=_slugs(
                allowed_model_authors, ALLOWED_MODEL_AUTHORS_FIELD
            ),
            approved_hosts=_slugs(approved_hosts, APPROVED_HOSTS_FIELD),
            blocked_hosts=_slugs(blocked_hosts, BLOCKED_HOSTS_FIELD),
            zero_data_retention=zero_data_retention is True,
        )
        policy._ensure_consistent()
        return policy

    @classmethod
    def from_payload(cls, payload: Any) -> "ModelPrivacyPolicy":
        if not isinstance(payload, Mapping):
            raise InvalidModelPrivacyPolicy("policy payload must be an object")
        try:
            return cls.build(
                allowed_model_authors=payload[ALLOWED_MODEL_AUTHORS_FIELD],
                approved_hosts=payload[APPROVED_HOSTS_FIELD],
                blocked_hosts=payload[BLOCKED_HOSTS_FIELD],
                zero_data_retention=payload.get(ZERO_DATA_RETENTION_FIELD, False),
            )
        except KeyError as exc:
            raise InvalidModelPrivacyPolicy(
                f"policy payload lacks {exc.args[0]}"
            ) from exc

    def to_payload(self) -> dict[str, Any]:
        return {
            ALLOWED_MODEL_AUTHORS_FIELD: list(self.allowed_model_authors),
            APPROVED_HOSTS_FIELD: list(self.approved_hosts),
            BLOCKED_HOSTS_FIELD: list(self.blocked_hosts),
            ZERO_DATA_RETENTION_FIELD: self.zero_data_retention,
        }

    def _ensure_consistent(self) -> None:
        if not self.allowed_model_authors:
            raise InvalidModelPrivacyPolicy("at least one model maker must be allowed")
        if not self.approved_hosts:
            raise InvalidModelPrivacyPolicy("at least one host must be approved")
        overlap = sorted(set(self.approved_hosts) & set(self.blocked_hosts))
        if overlap:
            raise InvalidModelPrivacyPolicy(
                f"hosts both approved and blocked: {overlap}"
            )


DEFAULT_MODEL_PRIVACY_POLICY = ModelPrivacyPolicy.build(
    allowed_model_authors=ALLOWED_MODEL_AUTHORS,
    approved_hosts=APPROVED_HOSTS,
    blocked_hosts=BLOCKED_HOSTS,
)


def model_author(model_id: str) -> str | None:
    author, separator, name = model_id.partition(MODEL_ID_SEPARATOR)
    if not separator or not author or not name:
        return None
    return author.removeprefix(LATEST_ALIAS_PREFIX)


def is_free_model(model_id: str) -> bool:
    return model_id.endswith(FREE_MODEL_SUFFIX)


def policy_violation(
    model_id: str, policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY
) -> PolicyViolation | None:
    author = model_author(model_id)
    if author is None:
        return PolicyViolation.INVALID_ID
    if is_free_model(model_id):
        return PolicyViolation.FREE_MODEL
    if author not in policy.allowed_model_authors:
        return PolicyViolation.AUTHOR_NOT_ALLOWED
    return None


def is_allowed_model(
    model_id: str, policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY
) -> bool:
    return policy_violation(model_id, policy) is None


def ensure_allowed_model(
    model_id: str, policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY
) -> None:
    violation = policy_violation(model_id, policy)
    if violation is not None:
        raise ModelOutsidePolicy(model_id, violation)


def host_of(endpoint_tag: str) -> str:
    return endpoint_tag.split(HOST_TAG_SEPARATOR, 1)[0].strip().lower()


def is_approved_host(
    endpoint_tag: str, policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY
) -> bool:
    host = host_of(endpoint_tag)
    return host in policy.approved_hosts and host not in policy.blocked_hosts


def approved_hosts_among(
    endpoint_tags: list[str], policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY
) -> list[str]:
    hosts = {host_of(tag) for tag in endpoint_tags if is_approved_host(tag, policy)}
    return [host for host in policy.approved_hosts if host in hosts]


def provider_preferences(
    policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY,
) -> dict[str, Any]:
    preferences: dict[str, Any] = {
        "data_collection": DENY_DATA_COLLECTION,
        "only": list(policy.approved_hosts),
        "ignore": list(policy.blocked_hosts),
        "allow_fallbacks": True,
    }
    if policy.zero_data_retention:
        preferences["zdr"] = True
    return preferences


def auto_router_patterns(
    policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY,
) -> list[str]:
    return [
        f"{author}{MODEL_ID_SEPARATOR}{ANY_MODEL_PATTERN}"
        for author in policy.allowed_model_authors
    ]


def auto_router_plugin(
    allowed_models: list[str] | None = None,
    policy: ModelPrivacyPolicy = DEFAULT_MODEL_PRIVACY_POLICY,
) -> dict[str, Any]:
    if allowed_models:
        for model_id in allowed_models:
            ensure_allowed_model(model_id, policy)
    return {
        "id": AUTO_ROUTER_PLUGIN_ID,
        "allowed_models": list(allowed_models)
        if allowed_models
        else auto_router_patterns(policy),
    }
