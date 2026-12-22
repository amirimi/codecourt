import hashlib

import pytest

from app.auth import client_options, safe_return_path
from app.config import GOOGLE_METADATA_URL, ConfigurationError, load_config
from app.identity import csrf_token, owner_reference, token_hash


SECRET = "s" * 40
SIGN_IN = {
    "GOOGLE_CLIENT_ID": "client",
    "GOOGLE_CLIENT_SECRET": "secret",
    "CODECOURT_SESSION_SECRET": SECRET,
    "CODECOURT_PUBLIC_ORIGIN": "https://codecourt.example",
}


def test_production_is_the_default_and_serves_guests_only_without_sign_in_variables():
    config = load_config({})
    assert config.environment == "production"
    assert config.sign_in is None


def test_a_server_still_configured_with_the_removed_execution_switch_starts():
    config = load_config({"CODECOURT_EDITED_CODE_EXECUTION": "disabled"})
    assert config.environment == "production"


def test_production_sign_in_uses_google_and_the_exact_public_callback():
    config = load_config(SIGN_IN)
    assert config.sign_in is not None
    assert config.sign_in.metadata_url == GOOGLE_METADATA_URL
    assert config.sign_in.callback_url == "https://codecourt.example/api/auth/callback"
    assert config.secure_cookies is True


GITHUB = {"GITHUB_CLIENT_ID": "github-client", "GITHUB_CLIENT_SECRET": "github-secret"}


def test_github_is_off_without_its_variables():
    assert load_config(SIGN_IN).github is None


def test_production_github_uses_github_and_the_exact_public_callback():
    github = load_config({**SIGN_IN, **GITHUB}).github
    assert github is not None
    assert github.authorize_url == "https://github.com/login/oauth/authorize"
    assert github.token_url == "https://github.com/login/oauth/access_token"
    assert github.api_base == "https://api.github.com"
    assert github.callback_url == "https://codecourt.example/api/auth/github/callback"


@pytest.mark.parametrize(
    ("environ", "message"),
    [
        ({**SIGN_IN, "GITHUB_CLIENT_ID": "github-client"}, "GITHUB_CLIENT_SECRET"),
        (GITHUB, "needs Google sign-in"),
        ({**SIGN_IN, **GITHUB, "CODECOURT_GITHUB_PUBLIC_BASE": "http://github.test"}, "only in the test"),
    ],
)
def test_github_fails_closed_on_invalid_settings(environ, message):
    with pytest.raises(ConfigurationError, match=message):
        load_config(environ)


@pytest.mark.parametrize("missing", ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "CODECOURT_SESSION_SECRET"])
def test_a_partly_configured_sign_in_refuses_to_start(missing):
    environ = {name: value for name, value in SIGN_IN.items() if name != missing}
    with pytest.raises(ConfigurationError, match=missing):
        load_config(environ)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"CODECOURT_PUBLIC_ORIGIN": "http://codecourt.example"}, "https"),
        ({"CODECOURT_PUBLIC_ORIGIN": "https://codecourt.example/app"}, "origin only"),
        ({"CODECOURT_PUBLIC_ORIGIN": ""}, "CODECOURT_PUBLIC_ORIGIN"),
        ({"CODECOURT_SESSION_SECRET": "short"}, "at least"),
        ({"CODECOURT_OIDC_METADATA_URL": "http://provider.test/.well-known/openid-configuration"}, "only in the test"),
        ({"CODECOURT_ENVIRONMENT": "staging"}, "CODECOURT_ENVIRONMENT"),
    ],
)
def test_production_fails_closed_on_invalid_settings(changes, message):
    with pytest.raises(ConfigurationError, match=message):
        load_config({**SIGN_IN, **changes})


def test_the_sign_in_client_reaches_the_provider_through_the_configured_proxy_only():
    direct = load_config(SIGN_IN)
    proxied = load_config({**SIGN_IN, "CODECOURT_OUTBOUND_PROXY": "http://egress:3128"})
    assert direct.sign_in is not None and proxied.sign_in is not None
    assert "proxy" not in client_options(direct.sign_in)
    assert client_options(proxied.sign_in)["proxy"] == "http://egress:3128"


@pytest.mark.parametrize("proxy", ["https://egress:3128", "http://egress", "http://user:pass@egress:3128", "http://egress:3128/x"])
def test_an_unusable_proxy_setting_refuses_to_start(proxy):
    with pytest.raises(ConfigurationError, match="CODECOURT_OUTBOUND_PROXY"):
        load_config({**SIGN_IN, "CODECOURT_OUTBOUND_PROXY": proxy})


def test_only_the_test_environment_accepts_another_provider():
    config = load_config(
        {
            **SIGN_IN,
            "CODECOURT_ENVIRONMENT": "test",
            "CODECOURT_PUBLIC_ORIGIN": "http://127.0.0.1:8000",
            "CODECOURT_OIDC_METADATA_URL": "http://oidc:9400/.well-known/openid-configuration",
        }
    )
    assert config.sign_in is not None
    assert config.sign_in.metadata_url == "http://oidc:9400/.well-known/openid-configuration"
    assert config.secure_cookies is False


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("/cases/tenant-profile-cache?signin=1", "/cases/tenant-profile-cache?signin=1"),
        ("/history#top", "/history"),
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("history", "/"),
        ("/api/auth/logout", "/"),
        ("/cases/x\r\nSet-Cookie: a=b", "/"),
    ],
)
def test_sign_in_returns_only_to_same_origin_pages(given, expected):
    assert safe_return_path(given) == expected


def test_a_legacy_uuid_cookie_hashes_as_the_release_that_issued_it_stored_it():
    lower = "11111111-1111-4111-8111-111111111111"
    assert token_hash(lower.upper()) == hashlib.sha256(lower.encode()).hexdigest()
    assert token_hash("opaque-token") == hashlib.sha256(b"opaque-token").hexdigest()


def test_the_browser_never_sees_an_owner_id_or_a_credential():
    owner_id = "11111111-1111-4111-8111-111111111111"
    assert owner_id not in owner_reference(owner_id)
    assert owner_reference(owner_id) != owner_reference("22222222-2222-4222-8222-222222222222")
    assert csrf_token("token") != csrf_token("other") and "token" not in csrf_token("token")


