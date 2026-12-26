"""No request can change provider or model behind the caller, and none can pick a key up from the shell."""

from pathlib import Path

import inference

BANNED = ("FallbackModel", "infer_model", "environ", "getenv", "openrouter", "API_KEY")


def test_the_package_names_no_fallback_no_key_and_no_model_by_string():
    sources = [path for path in Path(inference.__file__).parent.glob("*.py") if path.name != "fake_claude.py"]
    assert sources
    for path in sources:
        text = path.read_text()
        assert [word for word in BANNED if word in text] == [], path.name
