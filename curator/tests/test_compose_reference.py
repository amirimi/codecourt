"""The two reference plans composed by the real model once, with its replies recorded into the golden store, and the
same plans replayed offline from those replies alone.

Record, from `curator/` with the OpenRouter key in the environment:

    uv run pytest -m live tests/test_compose_reference.py -s
"""

import os
import time

import pytest

from curator.adapters.model import OpenRouterModel, RecordedModel, openrouter_client
from curator.adapters.store import FileStore
from curator.domain.contracts import Composition
from curator.domain.policy import Policy, policy_sha256
from curator.domain.prose import sentence_count
from curator.services.compose import plan
from curator.services.ports import Model
from tests.composing import LIMITS, composer, material
from tests.conftest import CURATOR, REFERENCE
from tests.reference_episode import reference


RUN = "compose-reference"


def recorded(policy: Policy, live: OpenRouterModel | None) -> RecordedModel:
    return RecordedModel(store=FileStore(REFERENCE), live=live, run_id=RUN, policy_sha256=policy_sha256(CURATOR / "policy.yaml"), model_id=policy.model.id)


def compose_both(model: Model, policy: Policy) -> list[Composition]:
    found = []
    for index in (0, 1):
        composed = plan(material(reference(), index), composer(model, policy))
        assert isinstance(composed, Composition), composed
        found.append(composed)
    return found


@pytest.mark.live
def test_record_the_reference_plans_from_the_real_model(policy):
    live = OpenRouterModel(
        client=openrouter_client(os.environ["OPEN_ROUTER_API_KEY"], policy.model.base_url),
        policy=policy.model,
        price=policy.price(),
        clock=time.monotonic,
    )
    for composed in compose_both(recorded(policy, live), policy):
        usage = composed.usage
        print(f"{composed.plan.family}: {usage.requests} requests, {usage.input_tokens} in, {usage.output_tokens} out, {usage.cost_usd:.4f} USD, {composed.attempts} attempts")


def slot_texts(composed: Composition) -> list[tuple[str, str]]:
    found = []
    for beat in composed.plan.beats:
        for slot, sentences in beat.prose.items():
            found.append((slot, " ".join(sentence.rendered for sentence in sentences)))
    for option in composed.plan.decisions[0].options:
        found += [("label", option.label), ("detail", option.detail), ("response", " ".join(sentence.rendered for sentence in option.response))]
    found.append(("payoff", " ".join(sentence.rendered for sentence in composed.plan.payoff)))
    return found


def test_the_recorded_reference_plans_replay_offline_within_their_slots(policy):
    built = reference()
    for index, composed in enumerate(compose_both(recorded(policy, None), policy)):
        record = built.episode.cuts[index]
        assert composed.plan.cuts == (record.id,)
        frame_manifest = next(manifest for manifest in composed.manifests if manifest.stage == "frame")
        assert set(frame_manifest.versions) <= set(record.admitted)
        for slot, text in slot_texts(composed):
            limit = LIMITS.limit(slot)
            if limit is not None:
                assert len(text) <= limit.characters and sentence_count(text) <= limit.sentences, (slot, text)
        for quote in composed.plan.quotes:
            version = built.episode.version(quote.version_id)
            assert version is not None and len(built.texts[version.text_sha256][quote.start:quote.end]) <= 320
        assert all(finding.verdict != "no" for finding in composed.findings)
