"""Committed options: accept and keep_existing on every decision, a narrower option only as some but not all of the
change's hunks whose partial version parses, a request only in a participant's own words, and LiCode shown two to
four of them."""

from dataclasses import dataclass, field, replace

from curator.adapters.licode_case import CAPACITY
from curator.domain.change_hunks import change_hunks
from curator.domain.contracts import Decision, Observation, Probe
from curator.domain.drafts import FrameAnswer, FrameOption, LineCite, option_problems, role_problems
from curator.domain.families import LINEAGE
from curator.domain.gates import capacity_problem
from curator.domain.plan import SKELETONS, Skeleton
from curator.services.briefs import Material
from curator.services.compose import Composer, Framed, narrowed
from tests.acceptance.pair import pair
from tests.composing import composer
from tests.test_compose import first_material

BEFORE = "def tag(name):\n    return name\n\n\ndef abi(soabi):\n    return soabi\n"
AFTER = "def tag(name):\n    return name.lower()\n\n\ndef abi(soabi):\n    return soabi.split('-')[1]\n"
HUNKS = change_hunks({"pkg/tags.py": (BEFORE, AFTER)})
CITE = (LineCite(excerpt="sessions", side="after", line=132),)


def framed_option(role: str, hunks: tuple[int, ...] = (), request: str = "") -> FrameOption:
    return FrameOption(role=role, label="L", detail="D", grounding="counterfactual", cites=CITE, hunks=hunks, request=request)


def answer(*roles: str) -> FrameAnswer:
    return FrameAnswer(topic="T", area="A", situation="S", context="C", options=tuple(framed_option(role) for role in roles))


def test_accept_and_keep_existing_are_required_and_the_optional_roles_may_be_left_out():
    assert role_problems(answer("accept", "keep_existing"), LINEAGE) == []
    assert role_problems(answer("accept", "keep_existing", "accept_narrower", "request"), LINEAGE) == []
    assert role_problems(answer("accept", "accept_narrower"), LINEAGE) != []
    assert role_problems(answer("accept", "keep_existing", "keep_existing"), LINEAGE) != []
    assert role_problems(answer("accept", "keep_existing", "defer"), LINEAGE) != []


def test_a_narrower_option_keeps_some_hunks_and_a_request_quotes_a_participant_word_for_word():
    assert option_problems(framed_option("accept_narrower", (1,)), HUNKS, ()) == []
    assert option_problems(framed_option("accept_narrower", (1, 2)), HUNKS, ()) != []
    comment = "Could you add a test\nfor a malformed suffix first?"
    assert option_problems(framed_option("request", request="add a test for a malformed suffix"), HUNKS, (comment,)) == []
    assert option_problems(framed_option("request", request="add a fuzz test"), HUNKS, (comment,)) != []
    assert option_problems(framed_option("accept", (1,)), HUNKS, ()) != []


@dataclass
class Recorded:
    """Records each partial version it is asked to run, and returns what the head returned under the version's label."""

    asked: list[dict[str, str]] = field(default_factory=list)

    def observe(self, probes: tuple[Probe, ...], revision: str, texts: dict[str, str], label: str) -> tuple[Observation, ...]:
        self.asked.append(texts)
        return tuple(Observation.model_validate({**{key: value for key, value in observation.model_dump().items() if key != "schema_version"}, "id": f"{observation.id}-n", "revision": label}) for observation in first_material().episode.observations[:1])


def narrow_framed(kept: tuple[int, ...]) -> Framed:
    options = tuple(pair().first.composition.plan.decisions[0].options)
    keep = next(option for option in options if option.role == "keep_existing")
    accept = next(option for option in options if option.role == "accept")
    narrow = accept.model_copy(update={"role": "accept_narrower", "hunks": kept})
    framed_answer = FrameAnswer(topic="T", area="A", situation="S", context="C", options=(framed_option("accept"), framed_option("keep_existing"), framed_option("accept_narrower", kept)))
    return Framed(answer=framed_answer, entry={}, options=(accept, keep, narrow), findings=())


def test_a_narrower_version_that_parses_runs_and_one_that_does_not_is_left_out(policy, limits):
    found = first_material()
    material = found.model_copy(update={"hunks": HUNKS, "bases": {"pkg/tags.py": BEFORE}})
    skeleton = skeleton_of(material)
    runner = Recorded()
    built = narrowed(material, composer_with(runner, policy, limits), narrow_framed((2,)), skeleton)
    assert runner.asked == [{"pkg/tags.py": BEFORE.replace("return soabi\n", "return soabi.split('-')[1]\n")}]
    assert built.material.episode.narrower is not None and built.observations
    assert "accept_narrower" in built.skeleton.roles
    broken = material.model_copy(update={"hunks": change_hunks({"pkg/tags.py": (BEFORE, AFTER.replace("return name.lower()", "return name.lower(("))}), "bases": {"pkg/tags.py": BEFORE}})
    dropped = narrowed(broken, composer_with(Recorded(), policy, limits), narrow_framed((1,)), skeleton)
    assert [option.role for option in dropped.framed.options] == ["accept", "keep_existing"]
    assert "accept_narrower" not in dropped.skeleton.roles and dropped.material.episode.narrower is None


def composer_with(runner: Recorded, policy, limits) -> Composer:
    return replace(composer(None, policy, limits), partials=runner)


def skeleton_of(material: Material) -> Skeleton:
    laid = SKELETONS[material.family.skeleton](material.episode, material.cut, material.family, material.excerpts, material.texts)
    assert isinstance(laid, Skeleton)
    return laid


def test_licode_is_shown_two_to_four_options_with_carry_and_keep_always_among_them():
    plan = pair().first.composition.plan
    decision = plan.decisions[0]
    two = Decision(id=decision.id, cut=decision.cut, question=None, options=tuple(option for option in decision.options if option.role in ("accept", "keep_existing")))
    without_keep = Decision(id=decision.id, cut=decision.cut, question=None, options=tuple(option for option in decision.options if option.role != "keep_existing"))
    assert capacity_problem(plan.model_copy(update={"decisions": (two,)}), pair().first.evidence, CAPACITY) is None
    reason = capacity_problem(plan.model_copy(update={"decisions": (without_keep,)}), pair().first.evidence, CAPACITY)
    assert reason is not None and reason[0] == "options_do_not_map"
