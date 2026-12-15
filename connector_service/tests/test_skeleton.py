import importlib
import inspect

import pytest

PORTS = {
    "chat_service": ("ChatService", {"send_message", "list_channels", "find_user_by_email"}),
    "chat_watch_service": (
        "ChatWatchService",
        {"subscribe", "renew", "unsubscribe", "get_message", "me", "ensure_channel_access"},
    ),
    "crm_service": (
        "CRMService",
        {"list_contacts", "get_contact", "search_contacts", "list_companies", "list_deals", "list_changes"},
    ),
    "email_service": ("EmailService", {"send", "reply", "get_message", "list_messages", "list_new"}),
    "calendar_service": (
        "CalendarService",
        {
            "list_calendars",
            "list_events",
            "get_event",
            "create_event",
            "update_event",
            "cancel_event",
        },
    ),
    "file_service": (
        "FileService",
        {"list_files", "get_file", "download", "upload", "delete"},
    ),
    "oauth_service": ("OAuthService", {"authorization_url", "exchange_code", "refresh", "revoke"}),
    "secret_resolver_service": ("SecretResolverService", {"save", "get", "delete"}),
    "metadata_store_service": (
        "MetadataStoreService",
        {
            "create_connection", "get_connection", "list_connections", "find_connections",
            "list_connections_needing_health", "mark_health_checked", "set_connection_status",
            "save_oauth_state", "consume_oauth_state", "put_secret", "get_secret", "delete_secret",
            "acquire_lock", "release_lock", "add_audit", "reserve_idempotency",
            "finish_idempotency", "get_cursor", "set_cursor",
            "get_watch", "find_watch_by_subscription", "save_watch", "delete_watch", "list_watches",
            "get_issue_watch", "find_issue_watches", "save_issue_watch", "delete_issue_watch",
            "list_issue_watches", "save_media_pointer", "get_media_pointer",
        },
    ),
    "issue_service": (
        "IssueService",
        {
            "list_projects", "get_project", "list_issue_types", "search_issues", "get_issue",
            "create_issue", "update_issue", "list_transitions", "transition_issue", "add_comment",
            "get_comment", "list_comments", "search_users", "me",
        },
    ),
    "issue_watch_service": (
        "IssueWatchService",
        {"register_webhook", "refresh_webhook", "delete_webhook", "list_webhooks"},
    ),
    "task_queue_service": ("TaskQueueService", {"enqueue", "claim", "complete", "fail"}),
    "messaging_service": ("MessagingService", {"send_message", "get_media"}),
    "bridge_login_service": (
        "BridgeLoginService",
        {"start_pairing", "wait_for_pairing", "login_status", "logout"},
    ),
}


@pytest.mark.parametrize("module_name", PORTS)
def test_port_declares_the_agreed_methods(module_name):
    class_name, methods = PORTS[module_name]
    port = getattr(importlib.import_module(f"connector_service.ports.{module_name}"), class_name)
    assert port.__abstractmethods__ == methods
    # authorization_url only builds a string, so it is the one method that is not async.
    for name in methods - {"authorization_url"}:
        assert inspect.iscoroutinefunction(getattr(port, name)), name


_HASH = "ab" * 32


def load(**env):
    from connector_service.config.settings import load_settings

    return load_settings({"PRODUCTS": f"voicelink:{_HASH}", **env})


@pytest.mark.parametrize("env", [{}, {"APP_ENV": ""}, {"APP_ENV": "prod"}])
def test_startup_fails_without_a_known_app_env(env):
    with pytest.raises(RuntimeError, match="APP_ENV"):
        load(**env)


def test_startup_fails_when_fakes_are_on_in_production():
    with pytest.raises(RuntimeError, match="USE_FAKE_ADAPTERS"):
        load(APP_ENV="production", USE_FAKE_ADAPTERS="true")


@pytest.mark.parametrize("url", ["http://connector.celerisone.com", "http://203.0.113.10"])
def test_plain_http_public_base_url_is_refused_in_production(url):
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        load(APP_ENV="production", PUBLIC_BASE_URL=url)


def test_https_public_base_url_loses_its_trailing_slash():
    settings = load(APP_ENV="production", PUBLIC_BASE_URL="https://connector.celerisone.com/")
    assert settings.public_base_url == "https://connector.celerisone.com"


def test_plain_http_public_base_url_is_allowed_outside_production():
    assert load(APP_ENV="development", PUBLIC_BASE_URL="http://127.0.0.1:5100").public_base_url


def test_unclear_fake_flag_is_refused():
    with pytest.raises(RuntimeError, match="USE_FAKE_ADAPTERS"):
        load(APP_ENV="development", USE_FAKE_ADAPTERS="yes please")


def test_real_adapters_are_the_default():
    settings = load(APP_ENV="development")
    assert settings.use_fake_adapters is False
    assert settings.port == 5100
    assert settings.mongodb_db == "connector_service"


def test_return_urls_are_split_into_a_list():
    settings = load(APP_ENV="test", ALLOWED_RETURN_URLS="http://a/x, http://b/y,")
    assert settings.allowed_return_urls == ("http://a/x", "http://b/y")


def test_secrets_do_not_show_when_settings_are_printed():
    settings = load(
        APP_ENV="test", SLACK_CLIENT_SECRET="s3cret-slack", TOKEN_ENCRYPTION_KEY="s3cret-key",
        MONGODB_URI="mongodb+srv://u:s3cret-db@host/x",
        MATRIX_BOT_ACCESS_TOKEN="s3cret-bot", MAUTRIX_PROVISIONING_SECRET="s3cret-provision",
    )
    assert "s3cret" not in repr(settings)


def test_credentials_do_not_show_when_printed():
    from connector_service.core.credentials import KeyCredential, OAuthCredential

    shown = repr(OAuthCredential(access_token="s3cret-a", refresh_token="s3cret-r"))
    shown += repr(KeyCredential(values={"api_key": "s3cret-k"}))
    assert "s3cret" not in shown


def test_registry_picks_real_or_fake_by_setting():
    from connector_service.config.registry import AdapterRegistry

    registry = AdapterRegistry()
    registry.register("slack", real=lambda: "real", fake=lambda: "fake")
    assert registry.get("slack", use_fake=False) == "real"
    assert registry.get("slack", use_fake=True) == "fake"


@pytest.mark.parametrize("connector", ["trello", "darwinbox"])
def test_registry_refuses_unknown_or_unbuilt_connectors(connector):
    from connector_service.config.registry import AdapterRegistry
    from connector_service.core.errors import ConnectorError

    with pytest.raises(ConnectorError) as caught:
        AdapterRegistry().get(connector, use_fake=False)
    assert caught.value.code == "NOT_FOUND"


def test_error_codes_carry_the_agreed_status_and_retry_rule():
    from connector_service.core.errors import ERROR_CODES, ConnectorError

    assert {code: status for code, (status, _) in ERROR_CODES.items()} == {
        "INVALID_INPUT": 400, "UNAUTHORIZED": 401, "FORBIDDEN": 403, "NOT_FOUND": 404,
        "NEEDS_RECONNECT": 409, "IDEMPOTENCY_CONFLICT": 409, "REQUEST_IN_PROGRESS": 409,
        "CURSOR_EXPIRED": 409, "RATE_LIMITED": 429, "PROVIDER_ERROR": 502,
        "OUTCOME_UNKNOWN": 502, "INTERNAL_ERROR": 500,
    }
    assert ConnectorError("RATE_LIMITED", "x").retryable is True
    assert ConnectorError("OUTCOME_UNKNOWN", "x").retryable is False
    assert ConnectorError("PROVIDER_ERROR", "x", retryable=True).retryable is True


@pytest.mark.parametrize("products", [None, "", "  ", "voicelink", "voicelink:abcd"])
def test_startup_fails_without_a_product_list(products):
    from connector_service.config.settings import load_settings

    with pytest.raises(RuntimeError, match="PRODUCTS"):
        load_settings({"APP_ENV": "development", "PRODUCTS": products})


def test_products_are_read_as_given():
    memry = "cd" * 32
    settings = load(APP_ENV="development", PRODUCTS=f"acme:{_HASH},memry:{memry}")
    assert settings.products == (("acme", _HASH), ("memry", memry))


def test_a_repeated_product_or_secret_hash_is_refused():
    from connector_service.config.settings import load_settings

    with pytest.raises(RuntimeError, match="more than once"):
        load_settings({"APP_ENV": "development", "PRODUCTS": f"acme:{_HASH},acme:{'cd' * 32}"})
    with pytest.raises(RuntimeError, match="same secret hash"):
        load_settings({"APP_ENV": "development", "PRODUCTS": f"acme:{_HASH},memry:{_HASH}"})
