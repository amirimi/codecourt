from illustrator.services.brief import PLAN_INSTRUCTIONS, case_text, plan_brief, review_brief, saved
from illustrator.domain.scenes import AFTER
from tests.conftest import recorded_plan


def test_the_plan_brief_carries_the_rulebook_the_guardians_and_the_room_in_a_box(repository):
    brief = plan_brief(repository.read_case("netrc-hostname-lookup"), repository.rulebook(), (), None)
    assert "## R12. Draw nothing rather than a distorted picture." in brief.system
    assert "at most 15 boxes and 18 wires" in brief.system
    assert "a flow row of 2 slots: labels of 20 characters, details of 21" in brief.system
    assert f'no id ends with "{AFTER}"' in brief.system
    assert brief.feedback == ()


def test_the_system_prefix_is_the_same_for_every_case_so_it_caches(repository):
    rulebook = repository.rulebook()
    systems = {plan_brief(repository.read_case(key), rulebook, (), None).system for key in repository.practice_order()}
    assert len(systems) == 1


def test_sources_reach_the_model_as_quoted_data_and_long_ones_are_cut(repository):
    text = case_text(repository.read_case("shared-ssl-context"))
    assert text.count("<quoted_source>") == 5
    assert saved("x" * 5_000).endswith("x\n[cut at 4,000 characters]")
    assert saved("short") == "short"
    assert '<view key="requirement"' in text and "which no step may cite" in text


def test_the_review_brief_holds_none_of_the_plan_instructions(repository):
    case = repository.read_case("shared-ssl-context")
    brief = review_brief(case, repository.rulebook(), recorded_plan("shared-ssl-context"))
    assert "You plan the illustration" not in brief.system + brief.case + brief.plan
    first_line = PLAN_INSTRUCTIONS.splitlines()[2]
    assert first_line not in brief.system
    assert '"layout": "flow"' in brief.plan
    assert "For each of these rules, answer once: R1, R3, R4, R6, R8, R9, R10, R11." in brief.system


def test_the_brief_shows_only_the_changed_lines_the_learner_sees(repository):
    case = repository.read_case("netrc-hostname-lookup")
    text = case_text(case)
    assert "host = ri.netloc.split(splitstr)[0]" in text
    assert "return (_netrc[login_i], _netrc[2])" not in text


def test_both_requests_read_how_the_case_adapts_its_sources(repository):
    case = repository.read_case("swallowed-cancellation")
    assert case.provenance.startswith("aiohttp-sse wrapped the wait on its ping task")
    text = case_text(case)
    assert f"<provenance>\n{case.provenance}\n</provenance>\n<unwind>" in text
    assert text in review_brief(case, repository.rulebook(), recorded_plan("shared-ssl-context")).case
