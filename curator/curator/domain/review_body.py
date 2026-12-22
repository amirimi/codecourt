"""The body of a shadow delivery's pull request (docs/curator.md section 13, "Delivery").

The body opens with the review notes: every editorial flag with the text it quotes, every templated slot and every
`unsure` review answer, per challenge, since none of them blocks delivery and the owner's reading on CodeCourt decides. Each challenge then gets its
function, the change a reader meets and the consequence that followed, each as its pull request and the two commits
its cut compares, then the table's rows with what each returned at those four commits. The gates, the review answers,
the quality signals and the model cost follow, so the owner can judge the challenge with its evidence beside it."""

from __future__ import annotations

import json
from typing import assert_never

from curator.domain.contracts import Bundle, Cut, Probe
from curator.domain.table import cell_of

CELL_CHARACTERS = 160
HEADER = (
    "Shadow delivery from the curator. Nothing merges without the owner. Review each challenge on CodeCourt from this "
    "branch, then merge or close this pull request."
)


def cell(text: str) -> str:
    """Text fit for one markdown table cell: one line, its pipes escaped, at most a fixed length."""
    flat = " ".join(text.split()).replace("|", "\\|")
    if len(flat) <= CELL_CHARACTERS:
        return flat
    return f"{flat[: CELL_CHARACTERS - 3]}..."


def journey_cut(bundle: Bundle) -> Cut:
    decision = bundle.plan.decisions[0]
    return next(cut for cut in bundle.cuts if cut.id == decision.cut)


def consequence_cut(bundle: Bundle, journey: Cut) -> Cut | None:
    return next((cut for cut in bundle.cuts if cut.prerequisite == journey.id), None)


def pull_number(bundle: Bundle, cut: Cut) -> str:
    version = next((version for version in bundle.versions if version.id == cut.subject), None)
    assert version is not None, f"the bundle of {bundle.case} holds no version for the cut's subject {cut.subject}"
    return version.native_id


def revisions(cut: Cut) -> tuple[str, str]:
    assert cut.code is not None, f"the cut {cut.id} compares no code"
    return cut.code.base, cut.code.reviewed


def cut_line(bundle: Bundle, label: str, cut: Cut) -> str:
    base, reviewed = revisions(cut)
    return f"- {label}: pull request {pull_number(bundle, cut)}, {cut.subject_title or 'untitled'}, compared from `{base[:10]}` to `{reviewed[:10]}`"


def probe_label(probe: Probe) -> str:
    match probe.tier:
        case "harness":
            member = probe.target.split("::", 1)[-1]
            return f"{member}({', '.join(json.dumps(value) for value in probe.args)})"
        case "tests":
            return probe.target
        case other:
            assert_never(other)


def observed(bundle: Bundle, probe: Probe, revision: str, packages: frozenset[str]) -> str:
    found = next((item for item in bundle.observations if item.probe_id == probe.id and item.revision == revision), None)
    if found is None:
        return "not observed"
    return cell_of(found, 1, packages) or found.outcome


def table_lines(bundle: Bundle, columns: tuple[tuple[str, str], ...], packages: frozenset[str]) -> list[str]:
    lines = ["| Row | " + " | ".join(label for label, _ in columns) + " |", "|---" * (len(columns) + 1) + "|"]
    for probe in bundle.probes:
        values = " | ".join(cell(observed(bundle, probe, revision, packages)) for _, revision in columns)
        lines.append(f"| {cell(probe_label(probe))} | {values} |")
    return lines


def gate_lines(bundle: Bundle) -> list[str]:
    passed = sum(1 for gate in bundle.gates if gate.passed)
    lines = [f"<details><summary>Gates: {passed} of {len(bundle.gates)} passed</summary>", "", "| Gate | Result | Detail |", "|---|---|---|"]
    for gate in bundle.gates:
        result = "failed"
        if gate.passed:
            result = "passed"
        lines.append(f"| {gate.id} | {result} | {cell(gate.detail)} |")
    return [*lines, "", "</details>"]


def review_lines(bundle: Bundle) -> list[str]:
    lines = ["<details><summary>Review answers</summary>", "", "| Rule | Answer | Note |", "|---|---|---|"]
    lines.extend(f"| {cell(finding.rule)} | {finding.verdict} | {cell(finding.note)} |" for finding in bundle.review)
    return [*lines, "", "</details>"]


def signal_lines(bundle: Bundle) -> list[str]:
    signals = bundle.quality.model_dump(exclude={"schema_version", "templated_slots"})
    return [f"- Quality signals: {', '.join(f'{name} {json.dumps(value)}' for name, value in signals.items())}"]


def challenge_section(bundle: Bundle, packages: frozenset[str]) -> list[str]:
    journey = journey_cut(bundle)
    consequence = consequence_cut(bundle, journey)
    columns = (("Change base", revisions(journey)[0]), ("Change head", revisions(journey)[1]))
    lines = [f"## {bundle.case}", "", f"- Function: `{bundle.function}`", cut_line(bundle, "Change", journey)]
    if consequence is not None:
        lines.append(cut_line(bundle, "Consequence", consequence))
        columns = (*columns, ("Consequence base", revisions(consequence)[0]), ("Consequence head", revisions(consequence)[1]))
    usage = bundle.usage
    lines.extend(signal_lines(bundle))
    lines.extend(
        [
            f"- Model cost: {usage.cost_usd:.4f} US dollars over {usage.input_tokens} input and {usage.output_tokens} output tokens, with {bundle.model}",
            "",
            *table_lines(bundle, columns, packages),
            "",
            *gate_lines(bundle),
            "",
            *review_lines(bundle),
        ]
    )
    return lines


def note_lines(bundle: Bundle) -> list[str]:
    notes = [f"  - Editorial flag `{flag.flag}`: {cell(flag.text)}" for flag in bundle.flags]
    notes += [f"  - Templated slot `{slot}`" for slot in bundle.quality.templated_slots]
    notes += [f"  - Review `{finding.rule}` answered unsure: {cell(finding.note)}" for finding in bundle.review if finding.verdict == "unsure"]
    if not notes:
        return [f"- `{bundle.case}`: no editorial flag, templated slot or unsure review answer"]
    return [f"- `{bundle.case}`:", *notes]


def review_body(challenges: tuple[tuple[Bundle, frozenset[str]], ...], journey_questions: tuple[str, ...]) -> str:
    """The pull request body for each challenge's bundle, its table read with the packages of the project it came
    from. What the owner should judge about a new journey's words comes with the review notes."""
    lines = [HEADER, "", "## Review notes", ""]
    for bundle, _ in challenges:
        lines.extend(note_lines(bundle))
    lines.extend(f"- {question}" for question in journey_questions)
    for bundle, packages in challenges:
        lines.extend(["", *challenge_section(bundle, packages)])
    return "\n".join(lines) + "\n"
