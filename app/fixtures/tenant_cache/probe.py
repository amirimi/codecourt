"""LiCode probe harness for the authored tenant cache example.

It observes one in-process path. Sequential requests from two tenants share one dictionary cache and one
store double. Nothing here says anything about eviction, expiry, shared caches, or concurrent requests.
"""
import json
import platform
import sys

REQUESTS = {
    "repeat": [("acme", 7), ("acme", 7)],
    "two_tenants": [("acme", 7), ("globex", 7)],
}


class Store:
    def __init__(self):
        self.loads = []

    def load(self, tenant_id, user_id):
        self.loads.append(f"{tenant_id}/{user_id}")
        return {"tenant": tenant_id, "user": user_id}


def load_get_profile(source):
    namespace = {"__builtins__": {}}
    exec(compile(source, "service/lookup.py", "exec"), namespace)
    return namespace["get_profile"]


def profile_tenant(profile):
    if isinstance(profile, dict):
        return str(profile.get("tenant"))
    return repr(profile)


def respond(get_profile, cache, store, tenant_id, user_id):
    try:
        profile = get_profile(cache, store, tenant_id, user_id)
    except Exception as error:
        return {"asked_by": tenant_id, "user": user_id, "raised": f"{type(error).__name__}: {error}"}
    return {"asked_by": tenant_id, "user": user_id, "profile_tenant": profile_tenant(profile)}


def observe_version(source, check):
    try:
        get_profile = load_get_profile(source)
        requests = REQUESTS[check]
    except Exception as error:
        return {"status": "error", "error": f"{type(error).__name__}: {error}"}
    cache = {}
    store = Store()
    responses = [respond(get_profile, cache, store, tenant_id, user_id) for tenant_id, user_id in requests]
    return {
        "status": "observed",
        "responses": responses,
        "store_loads": list(store.loads),
        "cache_keys": sorted(repr(key) for key in cache),
    }


def environment():
    return {
        "implementation": platform.python_implementation(),
        "python": platform.python_version(),
        "platform": sys.platform,
    }


def observe(sources, check):
    return {
        "check": check,
        "environment": environment(),
        "versions": {name: observe_version(source, check) for name, source in sources.items()},
    }


def differences(recorded, fresh, path="versions"):
    if isinstance(recorded, dict) and isinstance(fresh, dict):
        found = []
        for key in sorted(set(recorded) | set(fresh)):
            found.extend(differences(recorded.get(key), fresh.get(key), f"{path}.{key}"))
        return found
    if recorded != fresh:
        return [f"{path}: recorded {recorded!r}, observed {fresh!r}"]
    return []


def main(sources, check, recorded):
    observation = observe(sources, check)
    print(json.dumps(observation, indent=2, sort_keys=True))
    if recorded is None:
        return 0
    changed = differences(recorded["versions"], observation["versions"])
    if changed:
        print("The observation differs from the recorded one:", file=sys.stderr)
        for line in changed:
            print(f"  {line}", file=sys.stderr)
        return 1
    print("Reproduced the recorded observation.", file=sys.stderr)
    return 0
