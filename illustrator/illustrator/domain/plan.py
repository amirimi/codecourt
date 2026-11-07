"""The plan: the only thing the model writes. It names the drawing's parts, how they connect and the scenes that step
through them, and holds no coordinates and no markup."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from illustrator.domain.frozen import Frozen


Layout = Literal["flow", "timeline"]
When = Literal["before_call", "after_call"]
PartId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
SceneKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
RuleId = Annotated[str, StringConstraints(pattern=r"^R[0-9]{1,2}$")]


class Text(Frozen):
    words: str = Field(description="What the box says. Code text must be copied exactly from a line the case shows.")
    code: bool = Field(description="True when the words are code, a name or expression from the case.")


class Part(Frozen):
    id: PartId
    label: Text = Field(description="At most 28 characters.")
    detail: Text | None = Field(description="One line under the label, at most 36 characters, or null.")
    after_call_detail: Text | None = Field(
        description="Words shown only after the call, such as what the failure needs, at most 36 characters, or null."
    )


class Row(Frozen):
    slots: tuple[tuple[PartId, ...], ...] = Field(
        description="Each slot holds one part, or several parts that take turns in one place. An empty slot is an "
        "empty cell in a timeline."
    )


class Wire(Frozen):
    id: PartId
    source: PartId
    target: PartId


class Cite(Frozen):
    path: str | None = Field(description="A changed file's path, for a line in the diff, or null.")
    side: Literal["old", "new"] | None = Field(description="Which version of the changed file, or null.")
    view: str | None = Field(description="A code view's key, for a line in a context view, or null.")
    text: str = Field(description="The line's exact text, which must appear exactly once where it points.")


class Step(Frozen):
    title: str = Field(description="At most 60 characters.")
    text: str = Field(description="At most 160 characters.")
    cite: Cite
    lit: tuple[PartId, ...] = Field(description="Every part and wire this step lights. Steps do not add up.")
    warn: tuple[PartId, ...] = Field(description="Every part this step marks failing. Only after the call.")


class Scene(Frozen):
    key: SceneKey = Field(description="before and after for the two before-call scenes.")
    label: str = Field(description="At most 32 characters.")
    when: When
    event: int | None = Field(description="For an after-call scene, the Unwind event's position, counting from 1.")
    steps: tuple[Step, ...]


class Plan(Frozen):
    layout: Layout
    label: str = Field(description="Names the drawing for a screen reader, at most 120 characters.")
    parts: tuple[Part, ...] = Field(description="The boxes, at most 15.")
    rows: tuple[Row, ...]
    wires: tuple[Wire, ...] = Field(description="At most 18.")
    scenes: tuple[Scene, ...]


class Undrawn(Frozen):
    rule: RuleId = Field(description="The rule that stops the drawing.")
    reason: str


class PlanAnswer(Frozen):
    """What the model returns: a plan, or the reason no drawing can follow the rules."""

    kind: Literal["plan", "undrawn"]
    plan: Plan | None
    undrawn: Undrawn | None
