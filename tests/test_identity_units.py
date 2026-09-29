import dataclasses
import hashlib
from datetime import datetime, timezone

import pytest

from app import investigation_routes
from app.auth import client_options, safe_return_path
from app.cases import find_case
from app.config import GOOGLE_METADATA_URL, ConfigurationError, load_config
from app.identity import csrf_token, owner_reference, token_hash
from app.investigation import CommandRejected, Edit, Kept, Reproduce, RunCheck, fold


SECRET = "s" * 40
MOMENT = datetime(2026, 9, 29, tzinfo=timezone.utc)
SIGN_IN = {
    "GOOGLE_CLIENT_ID": "client",
    "GOOGLE_CLIENT_SECRET": "secret",
    "LICODE_SESSION_SECRET": SECRET,
    "LICODE_PUBLIC_ORIGIN": "https://licode.example",
}


def test_production_is_the_default_and_serves_guests_only_without_sign_in_variables():
    config = load_config({})
    assert config.environment == "production"
    assert config.sign_in is None
    assert config.edited_code_execution is True


def test_production_sign_in_uses_google_and_the_exact_public_callback():
    config = load_config(SIGN_IN)
    assert config.sign_in is not None
    assert config.sign_in.metadata_url == GOOGLE_METADATA_URL
    assert config.sign_in.callback_url == "https://licode.example/api/auth/callback"
    assert config.secure_cookies is True


@pytest.mark.parametrize("missing", ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "LICODE_SESSION_SECRET"])
def test_a_partly_configured_sign_in_refuses_to_start(missing):
    environ = {name: value for name, value in SIGN_IN.items() if name != missing}
    with pytest.raises(ConfigurationError, match=missing):
        load_config(environ)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"LICODE_PUBLIC_ORIGIN": "http://licode.example"}, "https"),
        ({"LICODE_PUBLIC_ORIGIN": "https://licode.example/app"}, "origin only"),
        ({"LICODE_PUBLIC_ORIGIN": ""}, "LICODE_PUBLIC_ORIGIN"),
        ({"LICODE_SESSION_SECRET": "short"}, "at least"),
        ({"LICODE_OIDC_METADATA_URL": "http://provider.test/.well-known/openid-configuration"}, "only in the test"),
        ({"LICODE_ENVIRONMENT": "staging"}, "LICODE_ENVIRONMENT"),
        ({"LICODE_EDITED_CODE_EXECUTION": "off"}, "enabled or disabled"),
    ],
)
def test_production_fails_closed_on_invalid_settings(changes, message):
    with pytest.raises(ConfigurationError, match=message):
        load_config({**SIGN_IN, **changes})


def test_the_sign_in_client_reaches_the_provider_through_the_configured_proxy_only():
    direct = load_config(SIGN_IN)
    proxied = load_config({**SIGN_IN, "LICODE_OUTBOUND_PROXY": "http://egress:3128"})
    assert direct.sign_in is not None and proxied.sign_in is not None
    assert "proxy" not in client_options(direct.sign_in)
    assert client_options(proxied.sign_in)["proxy"] == "http://egress:3128"


@pytest.mark.parametrize("proxy", ["https://egress:3128", "http://egress", "http://user:pass@egress:3128", "http://egress:3128/x"])
def test_an_unusable_proxy_setting_refuses_to_start(proxy):
    with pytest.raises(ConfigurationError, match="LICODE_OUTBOUND_PROXY"):
        load_config({**SIGN_IN, "LICODE_OUTBOUND_PROXY": proxy})


def test_only_the_test_environment_accepts_another_provider():
    config = load_config(
        {
            **SIGN_IN,
            "LICODE_ENVIRONMENT": "test",
            "LICODE_PUBLIC_ORIGIN": "http://127.0.0.1:8000",
            "LICODE_OIDC_METADATA_URL": "http://oidc:9400/.well-known/openid-configuration",
        }
    )
    assert config.sign_in is not None
    assert config.sign_in.metadata_url == "http://oidc:9400/.well-known/openid-configuration"
    assert config.secure_cookies is False


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("/investigate/tenant-profile-cache?investigation=abc", "/investigate/tenant-profile-cache?investigation=abc"),
        ("/history#top", "/history"),
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("history", "/"),
        ("/api/auth/logout", "/"),
        ("/items/x\r\nSet-Cookie: a=b", "/"),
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


def kept_record(edited: bool) -> Kept:
    return Kept(id=f"kept-{edited}", seq=3, run=2, record={"snapshot": {"edited": edited}}, at=MOMENT)


def edited_state(case_key: str):
    case = find_case(case_key)
    assert case is not None
    return case, fold(case, [])


def test_the_execution_switch_refuses_edited_code_and_only_edited_code(monkeypatch):
    case, state = edited_state("tenant-profile-cache")
    disabled = dataclasses.replace(investigation_routes.CONFIG, edited_code_execution=False)
    monkeypatch.setattr(investigation_routes, "CONFIG", disabled)
    investigation_routes.execution_policy(case, state, RunCheck(kind="run", check="two_tenants"))
    edited = dataclasses.replace(state, edits=(Edit(seq=1, source="def get_profile(): pass", at=MOMENT),))
    with pytest.raises(CommandRejected) as refused:
        investigation_routes.execution_policy(case, edited, RunCheck(kind="run", check="two_tenants"))
    assert refused.value.status == 403
    assert refused.value.code == "execution_disabled"


def test_the_execution_switch_refuses_reproducing_a_kept_edited_record(monkeypatch):
    case, state = edited_state("tenant-profile-cache")
    disabled = dataclasses.replace(investigation_routes.CONFIG, edited_code_execution=False)
    monkeypatch.setattr(investigation_routes, "CONFIG", disabled)
    kept = kept_record(edited=True)
    with pytest.raises(CommandRejected):
        investigation_routes.execution_policy(
            case, dataclasses.replace(state, kept=(kept,)), Reproduce(kind="reproduce", check=kept.id)
        )
    authored = kept_record(edited=False)
    investigation_routes.execution_policy(
        case, dataclasses.replace(state, kept=(authored,)), Reproduce(kind="reproduce", check=authored.id)
    )
