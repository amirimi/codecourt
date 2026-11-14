import pytest
import yaml

from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, PolicyError, check_policy
from tests.conftest import CURATOR


def raw_policy() -> dict:
    return yaml.safe_load((CURATOR / "policy.yaml").read_text())


def test_every_family_starts_in_shadow_and_none_is_qualified_for_auto(policy):
    assert all(not entry.auto_qualified for entry in policy.families.values())
    assert {mode for modes in policy.modes.values() for mode in modes.values()} == {"shadow"}


def test_a_profile_in_auto_for_a_family_that_has_not_qualified_is_refused():
    document = raw_policy()
    document["modes"]["psf-requests"]["F1"] = "auto"
    with pytest.raises(PolicyError, match="not qualified"):
        check_policy(Policy.model_validate(document), REGISTRY)


def test_a_qualified_family_may_run_in_auto_on_one_profile_while_others_stay_in_shadow():
    document = raw_policy()
    document["families"]["F1"]["auto_qualified"] = True
    document["modes"]["psf-requests"]["F1"] = "auto"
    policy = check_policy(Policy.model_validate(document), REGISTRY)
    assert policy.mode("psf-requests", "F1") == "auto"
    assert policy.mode("encode-httpx", "F1") == "shadow"


def test_a_policy_naming_an_unknown_family_is_refused():
    document = raw_policy()
    document["families"]["F9"] = {"enabled": True, "auto_qualified": False}
    with pytest.raises(PolicyError, match="F9"):
        check_policy(Policy.model_validate(document), REGISTRY)


def test_the_requests_profile_places_a_session_change_in_its_track(requests_profile):
    assert requests_profile.track_for(("src/requests/sessions.py",)).key == "requests-credentials"
    assert requests_profile.track_for(("docs/index.rst",)).key == "requests-credentials"
