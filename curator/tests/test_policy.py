import pytest
import yaml
from pydantic import ValidationError

from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, PolicyError, check_policy, model_policy_sha256
from curator.adapters.package_data import policy_file


def raw_policy() -> dict:
    return yaml.safe_load(policy_file().read_text())


def test_the_policy_holds_no_publication_mode():
    document = raw_policy()
    assert "modes" not in document and "auto_episodes_per_week" not in document
    assert all(set(entry) == {"enabled"} for entry in document["families"].values())


def test_a_policy_naming_an_unknown_family_is_refused():
    document = raw_policy()
    document["families"]["F9"] = {"enabled": True}
    with pytest.raises(PolicyError, match="F9"):
        check_policy(Policy.model_validate(document), REGISTRY)


def test_the_requests_profile_places_a_session_change_in_its_track(requests_profile):
    assert requests_profile.track_for(("src/requests/sessions.py",)).key == "requests-credentials"
    assert requests_profile.track_for(("docs/index.rst",)).key == "requests-credentials"


def test_editing_a_budget_or_a_family_keeps_the_job_keys_and_changing_the_model_changes_them():
    before = model_policy_sha256(Policy.model_validate(raw_policy()))
    document = raw_policy()
    document["families"]["lineage"]["enabled"] = not document["families"]["lineage"]["enabled"]
    document["budget"]["cost_usd"] = 9.0
    assert model_policy_sha256(Policy.model_validate(document)) == before
    document["model"]["id"] = "another/model"
    assert model_policy_sha256(Policy.model_validate(document)) != before


def test_the_policy_builds_only_one_package_from_source_at_one_version():
    assert Policy.model_validate(raw_policy()).tests_sandbox.source_builds == ("forbiddenfruit==0.1.4",)


@pytest.mark.parametrize("build", ["forbiddenfruit", "forbiddenfruit>=0.1.4", "forbiddenfruit==0.1.*", ":all:", "forbiddenfruit==0.1.4,!=0.1.5", "forbiddenfruit[x]==0.1.4", "forbiddenfruit @ https://example.org/f.tar.gz"])
def test_a_source_build_without_an_exact_version_is_refused(build):
    document = raw_policy()
    document["tests_sandbox"]["source_builds"] = [build]
    with pytest.raises(ValidationError, match="source build"):
        Policy.model_validate(document)
