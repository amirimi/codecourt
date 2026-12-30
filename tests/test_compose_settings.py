"""Every setting the app reads must reach its container in production.

Compose passes a container only the variables its `environment` lists, so a setting in `/opt/codecourt/.env` that the
list leaves out never reaches the app. The test overlay sets its own values, so the other suites cannot catch this.
"""

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).parent.parent
TEST_ONLY = {"CODECOURT_OIDC_METADATA_URL", "CODECOURT_GITHUB_PUBLIC_BASE", "CODECOURT_GITHUB_INTERNAL_BASE"}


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
    assert "CODECOURT_UMAMI_WEBSITE_ID" in settings_read()
    missing = settings_read() - TEST_ONLY - production_app_environment()
    assert missing == set(), f"Add these to the app's environment in compose.yaml: {sorted(missing)}"


def rotates(service: dict) -> bool:
    logging = service.get("logging") or {}
    options = logging.get("options") or {}
    return logging.get("driver") == "json-file" and bool(options.get("max-size")) and bool(options.get("max-file"))


def test_every_service_rotates_its_logs():
    """A service defined in compose.yaml rotates there. One the production file adds must rotate in that file."""
    base = yaml.load((ROOT / "compose.yaml").read_text(), Loader=ComposeLoader)["services"]
    production = yaml.load((ROOT / "deploy" / "compose.production.yaml").read_text(), Loader=ComposeLoader)["services"]
    unbounded = [name for name, service in base.items() if not rotates(service)]
    unbounded += [name for name, service in production.items() if name not in base and not rotates(service)]
    assert unbounded == [], f"Give these services the x-logging block: {unbounded}"


def services(*files: str) -> list[dict]:
    return [yaml.load((ROOT / file).read_text(), Loader=ComposeLoader)["services"] for file in files]


def test_grafana_runs_only_with_its_profile_and_is_published_on_loopback_through_the_gateway():
    base, production = services("compose.yaml", "deploy/compose.production.yaml")
    for name in ("dashboards-setup", "grafana"):
        assert base[name]["profiles"] == ["dashboards"]
        assert "ports" not in base[name] and "ports" not in production[name]
        assert set(production[name]["networks"]) <= {"backend", "front", "outbound"}
    assert "@sha256:" in base["grafana"]["image"]
    assert "slim" not in base["grafana"]["image"], "The slim image has no PostgreSQL data source."
    assert "127.0.0.1:3003:8082" in production["gateway"]["ports"]
    assert all(port.startswith("127.0.0.1:") for port in production["gateway"]["ports"])


def test_grafana_starts_afresh_with_each_release_so_a_changed_data_source_is_read():
    (base,) = services("compose.yaml")
    assert "RELEASE" in base["grafana"]["environment"]["GRAFANA_RELEASE"]


def test_only_the_owners_google_account_opens_grafana():
    base, production = services("compose.yaml", "deploy/compose.production.yaml")
    settings = base["grafana"]["environment"]
    assert settings["GF_AUTH_GOOGLE_ROLE_ATTRIBUTE_PATH"] == "email=='${GRAFANA_OWNER_EMAIL:-}' && 'Admin'"
    assert settings["GF_AUTH_GOOGLE_ROLE_ATTRIBUTE_STRICT"] == "true"
    assert settings["GF_AUTH_GOOGLE_SKIP_ORG_ROLE_SYNC"] == "false"
    assert settings["GF_AUTH_DISABLE_LOGIN_FORM"] == "true"
    assert settings["GF_AUTH_BASIC_ENABLED"] == "false"
    assert settings["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
    assert settings["GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION"] == "true"
    assert production["grafana"]["environment"]["HTTPS_PROXY"] == "http://egress:3128"


METRICS = ("prometheus", "node-exporter", "postgres-exporter")


def test_the_metrics_containers_have_no_way_out_and_no_way_in():
    base, production = services("compose.yaml", "deploy/compose.production.yaml")
    networks = yaml.load((ROOT / "deploy" / "compose.production.yaml").read_text(), Loader=ComposeLoader)["networks"]
    for name in METRICS:
        assert base[name]["profiles"] == ["metrics"]
        assert "@sha256:" in base[name]["image"]
        assert "ports" not in base[name] and "ports" not in production[name]
        assert all(networks[network].get("internal") is True for network in production[name]["networks"])


def test_no_container_holds_docker_s_socket_or_the_server_s_files():
    for file in services("compose.yaml", "deploy/compose.production.yaml"):
        mounts = [str(mount) for service in file.values() for mount in service.get("volumes") or []]
        assert not [mount for mount in mounts if "docker.sock" in mount or mount.startswith(("/:", "/run", "/var/run", "/proc", "/sys"))]
    (base,) = services("compose.yaml")
    assert base["node-exporter"]["volumes"] == ["${CODECOURT_FIGURES:-/var/lib/codecourt-figures}:/figures:ro"]


def test_the_gateway_publishes_neither_its_figures_nor_its_health_listener():
    base, production = services("compose.yaml", "deploy/compose.production.yaml")
    assert "127.0.0.1:8083" in base["gateway"]["healthcheck"]["test"][-1]
    assert not [port for port in production["gateway"]["ports"] if port.endswith((":8083", ":9180"))]
