"""Committed options: accept and keep_existing on every decision, and code alone decides the rest. A request exists
only from a participant's demand, a narrower option only from a participant's proposal and as the smallest proper subset
of the change's hunks whose partial version gives the central probe the change's own result, and CodeCourt is shown two
to four of them."""

from dataclasses import dataclass, field, replace

from curator.adapters.codecourt_case import CAPACITY
from curator.domain.change_hunks import change_hunks
from curator.domain.contracts import Decision, Observation, Probe
from curator.domain.drafts import FrameAnswer, FrameOption, LineCite, role_problems
from curator.domain.gates.adapter import capacity_problem
from curator.domain.offers import Offer, Remark
from curator.domain.plan import SKELETONS, Skeleton
from curator.services.briefs import Material
from curator.services.compose.frame import framed_options, offered_only
from curator.services.compose.options import decide, narrowed
from curator.services.compose.session import Composer, Decided
from tests.acceptance.pair import pair
from tests.composing import composer
from tests.test_compose import first_material

BEFORE = "def tag(name):\n    return name\n\n\ndef abi(soabi):\n    return soabi\n"
AFTER = "def tag(name):\n    return name.lower()\n\n\ndef abi(soabi):\n    return soabi.split('-')[1]\n"
HUNKS = change_hunks({"pkg/tags.py": (BEFORE, AFTER)})
CITE = (LineCite(excerpt="sessions", side="after", line=132),)
PROPOSAL = Remark(version="av_review", sentence="I think for this patch, we should focus on the suffix alone.")
DEMAND = Remark(version="av_comment", sentence="Could you add a test for a malformed suffix first?")


def framed_option(role: str) -> FrameOption:
    return FrameOption(role=role, label="L", detail="D", grounding="counterfactual", cites=CITE)


def answer(*roles: str) -> FrameAnswer:
    return FrameAnswer(topic="T", area="A", situation="S", context="C", options=tuple(framed_option(role) for role in roles))


def test_every_role_code_offers_is_required_and_any_other_role_is_dropped():
    offered = ("accept", "keep_existing", "request")
    assert role_problems(answer("accept", "keep_existing", "request"), offered) == []
    assert role_problems(answer("accept", "keep_existing"), offered) == ["the request option is missing, and code offers it"]
    kept = offered_only(answer("accept", "keep_existing", "accept_narrower", "keep_existing", "defer"), ("accept", "keep_existing"))
    assert [option.role for option in kept.options] == ["accept", "keep_existing"]


@dataclass
class Partial:
    """Runs partial versions: each probe gives `fixed` when the kept text holds that probe's marker, else `kept`, and
    every run is recorded."""

    template: Observation
    markers: dict[str, str]
    fixed: object = True
    kept: object = False
    asked: list[dict[str, str]] = field(default_factory=list)

    def observe(self, probes: tuple[Probe, ...], revision: str, texts: dict[str, str], label: str) -> tuple[Observation, ...]:
        self.asked.append(texts)
        found = []
        for probe in probes:
            value = self.kept
            if self.markers.get(probe.id, "\0") in texts.get("pkg/tags.py", ""):
                value = self.fixed
            found.append(self.template.model_copy(update={"id": f"{self.template.id}-{label}-{probe.id}", "probe_id": probe.id, "revision": label, "outcome": "value", "value": value, "exception": None}))
        return tuple(found)


def discriminating(material: Material) -> list[Probe]:
    return [probe for probe in material.episode.probes if probe.id in material.episode.discriminating]


def with_entry_points(material: Material) -> Material:
    """The material as if the probed function stood before the change, returning false there, with the synthetic
    two-hunk change in place of the real one."""
    base = material.cut.code.base
    observations = tuple(
        observation.model_copy(update={"outcome": "value", "value": False, "exception": None})
        if observation.revision == base and observation.probe_id in material.episode.discriminating else observation
        for observation in material.episode.observations
    )
    episode = material.episode.model_copy(update={"observations": observations})
    return material.model_copy(update={"episode": episode, "hunks": HUNKS, "bases": {"pkg/tags.py": BEFORE}})


def template_of(material: Material) -> Observation:
    return next(observation for observation in material.episode.observations if observation.probe_id in material.episode.discriminating and observation.revision == material.cut.code.reviewed)


PROPOSED = Offer(required=("accept", "keep_existing"), request=None, proposal=PROPOSAL)


def test_a_helper_the_change_introduces_is_no_entry_point_so_calling_it_directly_offers_no_narrower_option(policy, limits):
    material = first_material()
    runner = Partial(template=template_of(material), markers={})
    decided = decide(material, composer_with(runner, policy, limits), PROPOSED)
    assert decided == Decided(roles=("accept", "keep_existing"), hunks=(), request=None)
    assert runner.asked == []


def test_a_subset_that_fixes_some_inputs_the_change_fixes_and_not_others_is_a_narrower_option(policy, limits):
    material = with_entry_points(first_material())
    first, *rest = discriminating(material)
    runner = Partial(template=template_of(material), markers={first.id: "soabi.split"})
    decided = decide(material, composer_with(runner, policy, limits), Offer(required=("accept", "keep_existing"), request=None, proposal=PROPOSAL))
    assert decided.roles == ("accept", "keep_existing", "accept_narrower") and decided.hunks == (2,)
    assert len(runner.asked) == 2


def test_a_subset_that_behaves_as_the_full_change_on_every_input_offers_no_narrower_option(policy, limits):
    material = with_entry_points(first_material())
    runner = Partial(template=template_of(material), markers={probe.id: "" for probe in discriminating(material)})
    assert decide(material, composer_with(runner, policy, limits), PROPOSED).hunks == ()


def test_a_subset_that_behaves_as_the_existing_code_on_every_input_offers_no_narrower_option(policy, limits):
    material = with_entry_points(first_material())
    runner = Partial(template=template_of(material), markers={})
    assert decide(material, composer_with(runner, policy, limits), PROPOSED).hunks == ()


def test_a_partial_version_that_does_not_parse_is_never_run(policy, limits):
    material = with_entry_points(first_material())
    broken = material.model_copy(update={"hunks": change_hunks({"pkg/tags.py": (BEFORE, AFTER.replace("return name.lower()", "return name.lower(("))})})
    first, *rest = discriminating(material)
    runner = Partial(template=template_of(material), markers={first.id: "soabi.split"})
    assert decide(broken, composer_with(runner, policy, limits), PROPOSED).hunks == (2,)
    assert all("lower((" not in texts["pkg/tags.py"] for texts in runner.asked)


def test_without_a_proposal_no_partial_version_runs(policy, limits):
    material = with_entry_points(first_material())
    runner = Partial(template=template_of(material), markers={})
    decided = decide(material, composer_with(runner, policy, limits), Offer(required=("accept", "keep_existing"), request=DEMAND, proposal=None))
    assert decided.roles == ("accept", "keep_existing", "request") and runner.asked == []


def test_the_narrower_version_runs_every_discriminating_probe_and_the_options_carry_what_code_decided(policy, limits):
    material = with_entry_points(first_material())
    runner = Partial(template=template_of(material), markers={})
    built, observations = narrowed(material, composer_with(runner, policy, limits), (2,))
    assert runner.asked == [{"pkg/tags.py": BEFORE.replace("return soabi\n", "return soabi.split('-')[1]\n")}]
    assert built.episode.narrower is not None and len(observations) == len(discriminating(material))
    decided = Decided(roles=("accept", "keep_existing", "accept_narrower", "request"), hunks=(2,), request=DEMAND)
    options = framed_options(material, decided, answer("accept", "keep_existing", "accept_narrower", "request"), {}, limits)
    assert [(option.role, option.hunks, option.request) for option in options] == [("accept", (), ""), ("keep_existing", (), ""), ("accept_narrower", (2,), ""), ("request", (), DEMAND.sentence)]


def composer_with(runner: Partial, policy, limits) -> Composer:
    return replace(composer(None, policy, limits), partials=runner)


def skeleton_of(material: Material) -> Skeleton:
    laid = SKELETONS[material.family.skeleton](material.episode, material.cut, material.family, material.excerpts, material.texts)
    assert isinstance(laid, Skeleton)
    return laid


def test_codecourt_is_shown_two_to_four_options_with_carry_and_keep_always_among_them():
    plan = pair().first.composition.plan
    decision = plan.decisions[0]
    two = Decision(id=decision.id, cut=decision.cut, question=None, options=tuple(option for option in decision.options if option.role in ("accept", "keep_existing")))
    without_keep = Decision(id=decision.id, cut=decision.cut, question=None, options=tuple(option for option in decision.options if option.role != "keep_existing"))
    assert capacity_problem(plan.model_copy(update={"decisions": (two,)}), pair().first.evidence, CAPACITY) is None
    reason = capacity_problem(plan.model_copy(update={"decisions": (without_keep,)}), pair().first.evidence, CAPACITY)
    assert reason is not None and reason[0] == "options_do_not_map"
