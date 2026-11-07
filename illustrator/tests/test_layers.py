"""Each layer imports only the layers above it: domain, then layout, then services, then adapters, then the CLI."""

import re
from pathlib import Path

import pytest


PACKAGE = Path(__file__).parent.parent / "illustrator"
IMPORT = re.compile(r"^(?:from|import) illustrator\.(\w+)", re.MULTILINE)
ALLOWED = {
    "domain": {"domain"},
    "layout": {"domain", "layout"},
    "services": {"domain", "layout", "services"},
    "adapters": {"domain", "layout", "services", "adapters"},
}


@pytest.mark.parametrize("layer", sorted(ALLOWED))
def test_a_layer_imports_only_the_layers_above_it(layer):
    for path in (PACKAGE / layer).glob("*.py"):
        imported = set(IMPORT.findall(path.read_text()))
        assert imported <= ALLOWED[layer], f"{path.name} imports {sorted(imported - ALLOWED[layer])}"
