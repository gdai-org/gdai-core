import pytest

from gdai_core.model_privacy import (
    ALLOWED_MODEL_AUTHORS,
    APPROVED_HOSTS,
    AUTO_ROUTER_PLUGIN_ID,
    BLOCKED_HOSTS,
    DEFAULT_MODEL_PRIVACY_POLICY,
    InvalidModelPrivacyPolicy,
    ModelOutsidePolicy,
    ModelPrivacyPolicy,
    PolicyViolation,
    approved_hosts_among,
    auto_router_plugin,
    ensure_allowed_model,
    is_allowed_model,
    model_author,
    policy_violation,
    provider_preferences,
)


def test_allowed_authors_are_the_closed_and_chinese_open_weight_makers():
    assert set(ALLOWED_MODEL_AUTHORS) == {
        "anthropic",
        "openai",
        "google",
        "deepseek",
        "qwen",
        "moonshotai",
        "z-ai",
        "minimax",
    }


def test_approved_and_blocked_hosts_never_overlap():
    assert set(APPROVED_HOSTS) == {
        "anthropic",
        "openai",
        "google-vertex",
        "together",
        "fireworks",
        "deepinfra",
    }
    assert set(BLOCKED_HOSTS) == {
        "deepseek",
        "moonshotai",
        "alibaba",
        "z-ai",
        "minimax",
    }
    assert not set(APPROVED_HOSTS) & set(BLOCKED_HOSTS)


@pytest.mark.parametrize(
    "model_id",
    [
        "anthropic/claude-sonnet-5.5",
        "openai/gpt-6-luna",
        "google/gemini-3.5-flash",
        "deepseek/deepseek-v4.1-flash",
        "qwen/qwen3.5-9b",
        "moonshotai/kimi-k3",
        "z-ai/glm-5.3",
        "minimax/minimax-m3",
        "~anthropic/claude-sonnet-latest",
    ],
)
def test_models_of_allowed_authors_pass(model_id):
    assert is_allowed_model(model_id)
    ensure_allowed_model(model_id)


@pytest.mark.parametrize(
    ("model_id", "violation"),
    [
        ("deepseek/deepseek-v3.2:free", PolicyViolation.FREE_MODEL),
        ("openai/gpt-oss-20b:free", PolicyViolation.FREE_MODEL),
        ("meta-llama/llama-4-maverick", PolicyViolation.AUTHOR_NOT_ALLOWED),
        ("x-ai/grok-5", PolicyViolation.AUTHOR_NOT_ALLOWED),
        ("openrouter/auto", PolicyViolation.AUTHOR_NOT_ALLOWED),
        ("gpt-4o", PolicyViolation.INVALID_ID),
        ("/gpt-4o", PolicyViolation.INVALID_ID),
    ],
)
def test_free_and_unknown_models_are_refused(model_id, violation):
    assert policy_violation(model_id) == violation
    with pytest.raises(ModelOutsidePolicy) as raised:
        ensure_allowed_model(model_id)
    assert raised.value.violation == violation


def test_latest_alias_counts_as_its_author():
    assert model_author("~google/gemini-flash-latest") == "google"


def test_provider_preferences_deny_data_collection_and_pin_the_hosts():
    preferences = provider_preferences()

    assert preferences["data_collection"] == "deny"
    assert preferences["only"] == list(APPROVED_HOSTS)
    assert preferences["ignore"] == list(BLOCKED_HOSTS)
    assert preferences["allow_fallbacks"] is True
    assert "zdr" not in preferences


def test_zero_data_retention_is_opt_in():
    policy = ModelPrivacyPolicy.build(
        allowed_model_authors=["openai"],
        approved_hosts=["openai"],
        blocked_hosts=[],
        zero_data_retention=True,
    )

    assert provider_preferences(policy)["zdr"] is True


def test_provider_preferences_are_a_fresh_copy_each_time():
    provider_preferences()["only"].append("chutes")

    assert "chutes" not in provider_preferences()["only"]


def test_approved_hosts_come_from_endpoint_tags_in_policy_order():
    tags = [
        "siliconflow/fp8",
        "deepinfra/fp4",
        "together",
        "google-vertex/global",
        "deepseek",
    ]

    assert approved_hosts_among(tags) == ["google-vertex", "together", "deepinfra"]


def test_auto_router_without_candidates_is_limited_to_allowed_authors():
    plugin = auto_router_plugin()

    assert plugin["id"] == AUTO_ROUTER_PLUGIN_ID
    assert plugin["allowed_models"] == [
        f"{author}/*" for author in ALLOWED_MODEL_AUTHORS
    ]


def test_auto_router_refuses_candidates_outside_the_policy():
    with pytest.raises(ModelOutsidePolicy):
        auto_router_plugin(["openai/gpt-5.4-mini", "meta-llama/llama-4-maverick"])


STORED_POLICY = ModelPrivacyPolicy.build(
    allowed_model_authors=["openai", "anthropic"],
    approved_hosts=["openai", "google-vertex"],
    blocked_hosts=["deepseek"],
)


def test_a_stored_policy_replaces_the_default_lists():
    assert is_allowed_model("anthropic/claude-sonnet-5.5", STORED_POLICY)
    assert policy_violation("qwen/qwen3.5-9b", STORED_POLICY) == (
        PolicyViolation.AUTHOR_NOT_ALLOWED
    )
    assert provider_preferences(STORED_POLICY)["only"] == ["openai", "google-vertex"]
    assert provider_preferences(STORED_POLICY)["ignore"] == ["deepseek"]
    assert approved_hosts_among(["together", "openai"], STORED_POLICY) == ["openai"]
    assert auto_router_plugin(policy=STORED_POLICY)["allowed_models"] == [
        "openai/*",
        "anthropic/*",
    ]


def test_default_policy_holds_the_lists_of_adr_0114():
    assert DEFAULT_MODEL_PRIVACY_POLICY.allowed_model_authors == ALLOWED_MODEL_AUTHORS
    assert DEFAULT_MODEL_PRIVACY_POLICY.approved_hosts == APPROVED_HOSTS
    assert DEFAULT_MODEL_PRIVACY_POLICY.blocked_hosts == BLOCKED_HOSTS
    assert DEFAULT_MODEL_PRIVACY_POLICY.zero_data_retention is False


def test_policy_round_trips_through_its_payload():
    payload = STORED_POLICY.to_payload()

    assert payload == {
        "allowed_model_authors": ["openai", "anthropic"],
        "approved_hosts": ["openai", "google-vertex"],
        "blocked_hosts": ["deepseek"],
        "zero_data_retention": False,
    }
    assert ModelPrivacyPolicy.from_payload(payload) == STORED_POLICY


def test_slugs_are_trimmed_lowercased_and_deduplicated():
    policy = ModelPrivacyPolicy.build(
        allowed_model_authors=[" OpenAI ", "openai", "z-ai"],
        approved_hosts=["Google-Vertex"],
        blocked_hosts=[],
    )

    assert policy.allowed_model_authors == ("openai", "z-ai")
    assert policy.approved_hosts == ("google-vertex",)


@pytest.mark.parametrize(
    "payload",
    [
        {
            "allowed_model_authors": [],
            "approved_hosts": ["openai"],
            "blocked_hosts": [],
        },
        {
            "allowed_model_authors": ["openai"],
            "approved_hosts": [],
            "blocked_hosts": [],
        },
        {
            "allowed_model_authors": ["openai"],
            "approved_hosts": ["openai", "deepseek"],
            "blocked_hosts": ["deepseek"],
        },
        {
            "allowed_model_authors": ["open ai"],
            "approved_hosts": ["openai"],
            "blocked_hosts": [],
        },
        {
            "allowed_model_authors": "openai",
            "approved_hosts": ["openai"],
            "blocked_hosts": [],
        },
        {"allowed_model_authors": ["openai"], "approved_hosts": ["openai"]},
        ["openai"],
    ],
)
def test_inconsistent_policies_are_refused(payload):
    with pytest.raises(InvalidModelPrivacyPolicy):
        ModelPrivacyPolicy.from_payload(payload)


def test_zero_data_retention_only_turns_on_with_a_true_boolean():
    payload = {**STORED_POLICY.to_payload(), "zero_data_retention": "yes"}

    assert ModelPrivacyPolicy.from_payload(payload).zero_data_retention is False
