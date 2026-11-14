"""Reading the episode's relationships. A correction or revert names the behaviour a change introduced, as step 4 of
section 8 records it, so a change is corrected when a merged change corrects it or the behaviour it introduced."""

from __future__ import annotations

from curator.domain.contracts import Episode, RelationshipKind


def correcting_changes(episode: Episode, subject: str, kind: RelationshipKind) -> tuple[str, ...]:
    """The merged changes whose corroborated relationship of this kind targets the subject or what it introduced."""
    introduced = {item.target for item in episode.relationships if item.kind == "introduces" and item.source == subject}
    merged = {event.subject for event in episode.events if event.kind == "merged"}
    found = {
        item.source
        for item in episode.relationships
        if item.kind == kind and item.state == "corroborated" and item.source in merged and (item.target == subject or item.target in introduced)
    }
    return tuple(sorted(found))
