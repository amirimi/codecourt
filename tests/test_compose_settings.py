"""Every setting the app reads must reach its container in production.

Compose passes a container only the variables its `environment` lists, so a setting in `/opt/licode/.env` that the
list leaves out never reaches the app. The test overlay sets its own values, so the other suites cannot catch this.
"""

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).parent.parent
TEST_ONLY = {"LICODE_OIDC_METADATA_URL", "LICODE_GITHUB_PUBLIC_BASE", "LICODE_GITHUB_INTERNAL_BASE"}


class ComposeLoader(yaml.SafeLoader):
    """Reads Compose files, whose `!reset` and `!override` tags plain YAML doesn't know."""


def compose_tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> object:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_scalar(node)


ComposeLoader.add_multi_constructor("!", compose_tag)


def settings_read() -> set[str]:
    source = (ROOT / "app" / "config.py").read_text()
    names = set(re.findall(r'environ(?:\.get\(|\[)"([A-Z0-9_]+)"', source))
    names.update(re.findall(r'"([A-Z0-9_]+)"', re.search(r"SIGN_IN_VARIABLES = \(([^)]*)\)", source).group(1)))
    return names


def production_app_environment() -> set[str]:
    names: set[str] = set()
    for file in (ROOT / "compose.yaml", ROOT / "deploy" / "compose.production.yaml"):
        document = yaml.load(file.read_text(), Loader=ComposeLoader)
        names.update((document["services"]["app"].get("environment") or {}).keys())
    return names


def test_every_setting_the_app_reads_is_passed_to_its_production_container():
    assert "LICODE_UMAMI_WEBSITE_ID" in settings_read()
    missing = settings_read() - TEST_ONLY - production_app_environment()
    assert missing == set(), f"Add these to the app's environment in compose.yaml: {sorted(missing)}"
