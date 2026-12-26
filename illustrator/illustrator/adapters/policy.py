from __future__ import annotations

from importlib.resources import files

import yaml

from illustrator.domain.policy import Policy


def load_policy() -> Policy:
    return Policy.model_validate(yaml.safe_load((files("illustrator") / "policy.yaml").read_text()))
