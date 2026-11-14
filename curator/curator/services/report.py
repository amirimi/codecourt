"""Plain-text lines for a build: each journey's gates, its stop reason, and the run's usage."""

from __future__ import annotations

from curator.services.build import BuildReport, Journey


def journey_lines(journey: Journey) -> list[str]:
    lines = [f"{journey.family}:"]
    if journey.cut is not None and journey.cut.code is not None:
        lines.append(f"  cut reviewed {journey.cut.code.reviewed[:8]} against {journey.cut.code.teaching_base[:8]}")
    failed = [gate for gate in journey.gates if not gate.passed]
    if journey.gates:
        lines.append(f"  gates {len(journey.gates) - len(failed)} of {len(journey.gates)} passed")
    for gate in failed:
        lines.append(f"  {gate.id} failed: {gate.detail}")
    if journey.unrendered is not None:
        lines.append(f"  unrendered: {journey.unrendered.reason} ({journey.unrendered.detail})")
    if journey.stopped is not None:
        lines.append(f"  stopped: {journey.stopped.reason} at {journey.stopped.stage}: {journey.stopped.detail}")
    for flag in journey.flags:
        lines.append(f"  editorial flag {flag.flag}: {flag.text}")
    return lines


def report_lines(report: BuildReport) -> list[str]:
    lines = [f"seed {report.seed}"]
    if report.stopped is not None:
        lines.append(f"stopped: {report.stopped.reason} at {report.stopped.stage}: {report.stopped.detail}")
    for journey in report.journeys:
        lines.extend(journey_lines(journey))
    if report.usage is not None:
        usage = report.usage
        lines.append(f"usage: {usage.requests} requests, {usage.input_tokens} input and {usage.output_tokens} output tokens, {usage.sandbox_seconds:.1f} sandbox seconds, {usage.cost_usd:.4f} US dollars")
    if report.written is not None:
        lines.append(f"written to track {report.written}")
    return lines
