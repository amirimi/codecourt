import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from tests.support import native
from tests.support.browser import Browser as SupportBrowser


BASE_URL = "http://127.0.0.1:8000"
CASE = "inference-request-cancellation"
EDIT_WITH_TYPO = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(tsk)
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
"""
EDIT_THAT_AWAITS = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        audit.append("request cancelled")
        raise
"""
OUTCOME_WORDS = ("still waiting", "contradicted", "supported", "worker_at_request_end", "cancellation pending")


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


class Browser(SupportBrowser):
    """One guest tab that deletes everything it saved when the test closes it."""

    def open(self, case: str = CASE) -> dict:
        return super().open(case)

    def close(self) -> None:
        self.discard()


def latest_run(payload: dict) -> dict:
    return payload["investigation"]["runs"][-1]


def test_the_opening_payload_carries_no_observation_or_verdict():
    browser = Browser()
    try:
        payload = browser.open()
        without_code = {**payload, "case": {**payload["case"], "views": []}}
        text = json.dumps(without_code)
        for word in OUTCOME_WORDS:
            assert word not in text
        assert payload["case"]["provenance_label"] == "Authored example"
        assert payload["investigation"]["runs"] == []
        assert payload["investigation"]["prediction"] is None
        assert payload["investigation"]["change"]["additions"] == 1
    finally:
        browser.close()


def test_an_uncertain_prediction_then_both_checks_then_a_revision_and_a_kept_check():
    browser = Browser()
    browser.sign_in(f"caller-{uuid4().hex[:12]}", keep=False)
    try:
        investigation_id = browser.open()["investigation"]["id"]
        browser.run(investigation_id, "cancel", expected=409)

        payload = browser.command(investigation_id, {"kind": "predict", "expectation": "unsure", "confidence": 1})
        prediction = payload["investigation"]["prediction"]
        assert prediction["label"] == "Can't tell yet"
        assert prediction["confidence_label"] == "Guessing"

        normal = latest_run(browser.run(investigation_id, "normal"))
        assert normal["outcome"]["versions"]["proposed"]["value"] == "answer"
        assert normal["outcome"]["versions"]["comparison"]["value"] == "answer"
        assert normal["interpretation"]["status"] == "unresolved"
        assert normal["interpretation"]["versions_differ"] is False

        payload = browser.run(investigation_id, "cancel")
        cancel = latest_run(payload)
        assert [run["check"] for run in payload["investigation"]["runs"]] == ["normal", "cancel"]
        assert cancel["outcome"]["versions"]["proposed"]["worker_at_request_end"] == "still waiting"
        assert cancel["outcome"]["versions"]["comparison"]["worker_at_request_end"] == "cancelled"
        assert cancel["interpretation"]["status"] == "contradicted"
        assert cancel["interpretation"]["requirement"] == "differs"
        assert cancel["stale_reasons"] == []

        browser.command(investigation_id, {"kind": "predict", "expectation": "cancelled"}, expected=409)
        payload = browser.command(
            investigation_id,
            {"kind": "revise", "expectation": "keeps_running", "confidence": 4, "note": "shield detaches it"},
        )
        assert payload["investigation"]["prediction"]["label"] == "Can't tell yet"
        assert payload["investigation"]["revisions"][0]["after_run"] == cancel["number"] == 2

        browser.command(investigation_id, {"kind": "decide", "decision": "request_changes", "note": "C1 unmet"})
        payload = browser.command(investigation_id, {"kind": "keep", "run": cancel["seq"]})
        check_id = payload["event"]["id"]
        assert latest_run(payload)["kept_as"] == check_id

        history = browser.client.get("/api/history").json()
        listed = history["entries"][0]["kept"]
        assert [check["id"] for check in listed] == [check_id]
        assert listed[0]["status"] == "contradicted"
        assert listed[0]["stale_reasons"] == []
        assert history["entries"][0]["stage"] == "kept"
    finally:
        browser.close()


def test_a_skipped_prediction_is_explicit_and_final():
    browser = Browser()
    try:
        investigation_id = browser.open()["investigation"]["id"]
        payload = browser.command(investigation_id, {"kind": "skip_prediction"})
        assert payload["investigation"]["prediction"] == {
            "skipped": True,
            "seq": 1,
            "snapshot": "proposed 2193f8d",
            "on_current_snapshot": True,
            "at": payload["investigation"]["prediction"]["at"],
        }
        browser.command(investigation_id, {"kind": "predict", "expectation": "cancelled"}, expected=409)
        assert latest_run(browser.run(investigation_id, "cancel"))["interpretation"][
            "status"
        ] == "contradicted"
    finally:
        browser.close()


def test_an_execution_failure_and_an_edit_leave_earlier_evidence_stale_until_restored():
    browser = Browser()
    try:
        opened = browser.open()
        investigation_id = opened["investigation"]["id"]
        proposed = opened["case"]["proposed_source"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        first = latest_run(browser.run(investigation_id, "cancel"))

        rejected = browser.command(
            investigation_id,
            {"kind": "edit", "source": "async def run_request(worker, audit):\n    import os\n"},
            expected=422,
        )
        assert rejected["detail"] == "Line 2 uses Import, which this check does not run."

        payload = browser.command(investigation_id, {"kind": "edit", "source": EDIT_WITH_TYPO})
        assert payload["investigation"]["current"]["edited"] is True
        assert payload["investigation"]["runs"][0]["stale_reasons"] == ["The code under review changed after this run."]

        failed = latest_run(browser.run(investigation_id, "cancel"))
        assert failed["outcome"]["versions"]["proposed"]["request"] == "raised"
        assert failed["interpretation"]["status"] == "unresolved"
        assert "NameError" in failed["interpretation"]["reason"]
        browser.command(investigation_id, {"kind": "keep", "run": first["seq"]}, expected=409)

        browser.command(investigation_id, {"kind": "edit", "source": EDIT_THAT_AWAITS})
        fixed = latest_run(browser.run(investigation_id, "cancel"))
        assert fixed["interpretation"]["status"] == "supported"
        assert fixed["edited"] is True

        payload = browser.command(investigation_id, {"kind": "edit", "source": proposed})
        assert payload["investigation"]["runs"][0]["stale_reasons"] == []
        assert payload["investigation"]["runs"][-1]["stale_reasons"] == ["The code under review changed after this run."]
    finally:
        browser.close()


def test_a_kept_check_reopens_exports_and_reproduces(tmp_path: Path):
    browser = Browser()
    try:
        investigation_id = browser.open()["investigation"]["id"]
        browser.command(investigation_id, {"kind": "predict", "expectation": "keeps_running", "confidence": 2})
        run = latest_run(browser.run(investigation_id, "cancel"))
        check_id = browser.command(investigation_id, {"kind": "keep", "run": run["seq"]})["event"]["id"]

        detail = browser.client.get(f"/api/checks/{check_id}").json()["check"]
        record = detail["record"]
        assert record["prediction"]["label"] == "The worker keeps running"
        assert record["observation"]["provenance"] == "reported by your browser"
        assert record["interpretation"]["status"] == "contradicted"
        assert detail["investigation_url"] == f"/investigate/{CASE}?investigation={investigation_id}&run=1"

        reproduced = browser.reproduce(check_id)["check"]
        assert reproduced["reproductions"][-1]["reproduced"] is True

        exported = browser.client.get(detail["downloads"]["record"])
        assert exported.headers["content-disposition"].startswith("attachment;")
        assert exported.json()["status_at_export"]["stale_reasons"] == []

        script = browser.client.get(detail["downloads"]["script"])
        assert script.headers["content-type"].startswith("text/x-python")
        path = tmp_path / record["reproduction"]["file"]
        path.write_text(script.text)
        process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
        assert process.returncode == 0, process.stderr
        assert json.loads(process.stdout)["versions"] == record["observation"]["document"]["versions"]

        browser.command(investigation_id, {"kind": "edit", "source": EDIT_THAT_AWAITS})
        stale = browser.client.get(f"/api/checks/{check_id}").json()["check"]
        assert stale["stale_reasons"] == ["The code under review changed after this check."]
        assert stale["record"] == record
        assert browser.reproduce(check_id)["check"]["reproductions"][-1][
            "reproduced"
        ] is True
    finally:
        browser.close()


def test_another_browser_cannot_read_or_change_an_investigation():
    owner = Browser()
    stranger = Browser()
    try:
        investigation_id = owner.open()["investigation"]["id"]
        assert stranger.client.get(f"/api/investigations/{investigation_id}").status_code == 404
        stranger.command(investigation_id, {"kind": "skip_prediction"}, expected=404)
    finally:
        owner.close()
        stranger.close()


def test_starting_over_keeps_the_earlier_investigation_intact():
    browser = Browser()
    try:
        first = browser.open()["investigation"]["id"]
        browser.command(first, {"kind": "skip_prediction"})
        second = browser.client.post(f"/api/cases/{CASE}/investigations").json()["investigation"]
        assert second["id"] != first
        assert second["prediction"] is None
        assert browser.open()["investigation"]["id"] == second["id"]
        assert browser.client.get(f"/api/investigations/{first}").json()["investigation"]["prediction"]["skipped"]
    finally:
        browser.close()


TENANT = "tenant-profile-cache"


def test_the_reviewed_approval_sequence_cannot_carry_merge_onto_the_shielded_snapshot():
    browser = Browser()
    browser.sign_in(f"caller-{uuid4().hex[:12]}", keep=False)
    try:
        opened = browser.open()
        investigation_id = opened["investigation"]["id"]
        case = opened["case"]
        browser.command(investigation_id, {"kind": "predict", "expectation": "cancelled"})
        browser.command(investigation_id, {"kind": "edit", "source": case["base_source"]})
        assert latest_run(browser.run(investigation_id, "cancel"))["interpretation"]["status"] == "supported"
        payload = browser.command(investigation_id, {"kind": "decide", "decision": "merge", "note": "direct await cancels the worker"})
        assert payload["investigation"]["call"]["status"] == "current"

        payload = browser.command(investigation_id, {"kind": "edit", "source": case["proposed_source"]})
        call = payload["investigation"]["call"]
        assert call["status"] == "needs_reaffirmation"
        merge = payload["investigation"]["decisions"][-1]
        assert merge["covers_current"] is False
        assert merge["reasons"] == ["The code under review changed after this call."]
        assert merge["snapshot"].startswith("edited ")

        shielded = latest_run(browser.run(investigation_id, "cancel"))
        assert shielded["interpretation"]["status"] == "contradicted"
        check_id = browser.command(investigation_id, {"kind": "keep", "run": shielded["seq"]})["event"]["id"]
        detail = browser.client.get(f"/api/checks/{check_id}").json()["check"]
        assert detail["record"]["decision"] is None
        assert [call["label"] for call in detail["record"]["calls_on_other_code"]] == ["Merge"]
        assert detail["call_binding"]["status"] == "none"

        home = browser.client.get("/api/home").json()
        resume = next(entry for entry in home["continue"] if entry["kind"] == "investigation")
        assert resume["stage"] == "deciding"
        assert "Your Merge call covers earlier code and needs reaffirming" in resume["details"]

        payload = browser.command(investigation_id, {"kind": "edit", "source": case["base_source"]})
        assert payload["investigation"]["call"]["status"] == "current"
    finally:
        browser.close()


def test_the_tenant_case_runs_through_the_same_routes_in_its_own_words():
    browser = Browser()
    try:
        opened = browser.open(TENANT)
        text = json.dumps({**opened["case"], "views": []})
        for word in ("worker", "cancel", "asyncio", "shield"):
            assert word not in text.lower()
        investigation_id = opened["investigation"]["id"]
        assert opened["case"]["predictions"][-1] == {"key": "unsure", "label": "Can't tell yet", "uncertain": True}
        browser.run(investigation_id, "cancel", expected=422)
        browser.command(investigation_id, {"kind": "predict", "expectation": "isolated", "confidence": 3})

        repeat = latest_run(browser.run(investigation_id, "repeat"))
        assert repeat["interpretation"]["status"] == "unresolved"
        assert repeat["interpretation"]["versions_differ"] is False
        assert {"label": "Store reads", "proposed": "1", "comparison": "2"} in repeat["outcome"]["table"]

        split = latest_run(browser.run(investigation_id, "two_tenants"))
        assert split["interpretation"]["status"] == "contradicted"
        assert {"label": "globex asks for user 7", "proposed": "Got acme's profile", "comparison": "Got globex's profile"} in split["outcome"]["table"]
        assert "in-process cache shared by two tenants" in split["interpretation"]["scope"]

        check_id = browser.command(investigation_id, {"kind": "keep", "run": split["seq"]})["event"]["id"]
        script = browser.client.get(f"/api/checks/{check_id}/check.py").text
        path = Path(f"/tmp/licode_tenant_{check_id[:8]}.py")
        path.write_text(script)
        process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
        path.unlink()
        assert process.returncode == 0, process.stderr
    finally:
        browser.close()


def test_home_history_and_patterns_describe_an_investigation_only_session():
    browser = Browser()
    browser.sign_in(f"caller-{uuid4().hex[:12]}", keep=False)
    try:
        empty = browser.client.get("/api/home").json()
        assert empty["continue"] == []
        assert {"investigate", "kept_count"}.isdisjoint(empty)
        assert [case["key"] for case in browser.client.get("/api/investigate").json()["cases"]] == [CASE, TENANT]
        assert browser.client.get("/api/patterns").json()["investigation"]["investigation_count"] == 0

        investigation_id = browser.open()["investigation"]["id"]
        assert browser.client.get("/api/history").json()["entries"] == []
        browser.command(investigation_id, {"kind": "predict", "expectation": "unsure"})
        browser.run(investigation_id, "cancel")
        browser.command(investigation_id, {"kind": "decide", "decision": "request_changes"})

        home = browser.client.get("/api/home").json()
        assert [entry["id"] for entry in home["continue"]] == [investigation_id]
        assert home["continue"][0]["url"] == f"/investigate/{CASE}?investigation={investigation_id}"
        assert home["continue"][0]["stage_label"] == "Call made, evidence not kept"

        patterns = browser.client.get("/api/patterns").json()
        assert set(patterns) == {"investigation"}
        assert patterns["investigation"]["calls"] == 1
        assert patterns["investigation"]["uncertain"] == 1
        history = browser.client.get("/api/history").json()
        assert set(history) == {"entries"}
        assert history["entries"][0]["outcome_type"] == "Scoped execution evidence"
        assert browser.client.get("/api/settings").json()["activity"] == {"calls": 0, "investigations": 1, "kept_checks": 0}
    finally:
        browser.close()


def test_starting_over_lists_the_earlier_investigation_on_the_new_one():
    browser = Browser()
    try:
        first = browser.open()["investigation"]["id"]
        browser.command(first, {"kind": "skip_prediction"})
        second = browser.client.post(f"/api/cases/{CASE}/investigations").json()["investigation"]
        assert [entry["id"] for entry in second["earlier"]] == [first]
        assert second["earlier"][0]["url"] == f"/investigate/{CASE}?investigation={first}"
        index = browser.client.get("/api/investigate").json()["cases"][0]
        assert index["latest"]["id"] == first
        assert index["investigation_count"] == 1
    finally:
        browser.close()


def test_legacy_calls_and_records_keep_their_meaning():
    browser = Browser()
    browser.sign_in(f"caller-{uuid4().hex[:12]}", keep=False)
    try:
        opened = browser.open()
        investigation_id = opened["investigation"]["id"]
        case = opened["case"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        browser.command(investigation_id, {"kind": "edit", "source": case["base_source"]})
        browser.run(investigation_id, "cancel")
        browser.command(investigation_id, {"kind": "decide", "decision": "merge", "note": "legacy"})
        browser.command(investigation_id, {"kind": "edit", "source": case["proposed_source"]})
        shielded = latest_run(browser.run(investigation_id, "cancel"))
        check_id = browser.command(investigation_id, {"kind": "keep", "run": shielded["seq"]})["event"]["id"]

        with psycopg.connect(database_url()) as connection:
            decided_at = connection.execute(
                "SELECT created_at FROM investigation_events WHERE investigation_id = %s AND kind = 'decided'",
                (investigation_id,),
            ).fetchone()[0]
            connection.execute(
                "UPDATE investigation_events SET payload = (payload::jsonb - 'basis' - 'evidence')::json "
                "WHERE investigation_id = %s AND kind = 'decided'",
                (investigation_id,),
            )
            connection.execute(
                "UPDATE investigation_events SET payload = jsonb_set("
                "(payload::jsonb #- '{record,calls_on_other_code}'), '{record,decision}', "
                "jsonb_build_object('decision', 'merge', 'label', 'Merge', 'note', 'legacy', 'at', %s::text))::json "
                "WHERE id = %s",
                (decided_at.isoformat(), check_id),
            )

        payload = browser.client.get(f"/api/investigations/{investigation_id}").json()["investigation"]
        merge = payload["decisions"][0]
        assert merge["basis"] == "inferred"
        assert merge["covers_current"] is False
        detail = browser.client.get(f"/api/checks/{check_id}").json()["check"]
        assert detail["record"]["decision"]["label"] == "Merge"
        assert detail["call_binding"]["status"] == "other_code"
    finally:
        browser.close()


@pytest.mark.parametrize(
    ("case_key", "check", "variant"),
    [(CASE, "cancel", "base_source"), (TENANT, "two_tenants", "base_source")],
)
def test_a_stale_tab_cannot_approve_code_it_never_saw(case_key: str, check: str, variant: str):
    browser = Browser()
    browser.sign_in(f"caller-{uuid4().hex[:12]}", keep=False)
    try:
        opened = browser.open(case_key)
        investigation_id = opened["investigation"]["id"]
        case = opened["case"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        browser.command(investigation_id, {"kind": "edit", "source": case[variant]})
        tab_a = browser.run(investigation_id, check)["investigation"]["view"]

        browser.command(investigation_id, {"kind": "edit", "source": case["proposed_source"]})
        with psycopg.connect(database_url()) as connection:
            before = connection.execute(
                "SELECT count(*) FROM investigation_events WHERE investigation_id = %s", (investigation_id,)
            ).fetchone()[0]
        stale = browser.client.post(
            f"/api/investigations/{investigation_id}/commands",
            json={"kind": "decide", "decision": "merge", "note": "the version I saw was sound", "view": tab_a},
        )
        assert stale.status_code == 409
        detail = stale.json()["detail"]
        assert detail["code"] == "stale_view"
        assert detail["reasons"] == [
            "The code under review changed since this page was loaded.",
            "1 newer event was recorded since this page was loaded.",
        ]
        assert detail["workbench"]["investigation"]["current"]["snapshot_label"].startswith("proposed ")
        with psycopg.connect(database_url()) as connection:
            after = connection.execute(
                "SELECT count(*) FROM investigation_events WHERE investigation_id = %s", (investigation_id,)
            ).fetchone()[0]
        assert after == before

        run = latest_run(browser.run(investigation_id, check))
        assert run["interpretation"]["status"] == "contradicted"
        check_id = browser.command(investigation_id, {"kind": "keep", "run": run["seq"]})["event"]["id"]
        record = browser.client.get(f"/api/checks/{check_id}").json()["check"]["record"]
        assert record["decision"] is None
        assert record["calls_on_other_code"] == []

        current = browser.command(investigation_id, {"kind": "decide", "decision": "request_changes"})
        assert current["investigation"]["call"]["status"] == "current"
    finally:
        browser.close()


def test_a_stale_run_is_refused_before_it_executes_and_again_when_it_is_recorded():
    browser = Browser()
    try:
        opened = browser.open(TENANT)
        investigation_id = opened["investigation"]["id"]
        held = opened["investigation"]["view"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        browser.command(investigation_id, {"kind": "edit", "source": opened["case"]["base_source"]})
        prepare = f"/api/investigations/{investigation_id}/runs/prepare"
        stale = browser.client.post(prepare, json={"check": "two_tenants", "view": held})
        assert stale.status_code == 409
        assert stale.json()["detail"]["code"] == "stale_view"
        assert stale.json()["detail"]["workbench"]["investigation"]["runs"] == []

        seen = browser.view_of(investigation_id)
        prepared = browser.client.post(prepare, json={"check": "two_tenants", "view": seen}).json()
        assert prepared["runtime"]["version"] == "314.0.7"
        assert prepared["limits"] == {"wall_clock_seconds": 10, "output_bytes": 16384}
        execution = native.execution(prepared["script"])
        browser.command(investigation_id, {"kind": "edit", "source": opened["case"]["proposed_source"]})
        commands = f"/api/investigations/{investigation_id}/commands"
        late = browser.client.post(commands, json={"kind": "run", "check": "two_tenants", "execution": execution, "view": seen})
        assert late.status_code == 409
        assert late.json()["detail"]["code"] == "stale_view"

        other_code = browser.client.post(
            commands,
            json={"kind": "run", "check": "two_tenants", "execution": execution, "view": browser.view_of(investigation_id)},
        )
        assert other_code.status_code == 409
        assert other_code.json()["detail"] == {
            "code": "script_mismatch",
            "message": "Your browser ran a script other than the one LiCode composed for this code, so nothing was recorded.",
        }
        missing = browser.client.post(commands, json={"kind": "run", "check": "two_tenants", "execution": execution})
        assert missing.status_code == 422
        assert missing.json()["detail"] == "Send the view this command was made from."
        assert browser.client.get(f"/api/investigations/{investigation_id}").json()["investigation"]["runs"] == []
    finally:
        browser.close()


def test_a_run_reports_where_it_was_observed_and_what_bounded_it():
    browser = Browser()
    try:
        investigation_id = browser.open(TENANT)["investigation"]["id"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        run = latest_run(browser.run(investigation_id, "two_tenants"))
        assert run["execution"] == {
            "where": "browser",
            "label": "Observed in your browser · Pyodide 314.0.7 (CPython 3.14.2)",
            "limits": ["10 s wall clock", "16 KiB of stdout and 16 KiB of stderr"],
            "command": None,
            "note": "LiCode checked the script digest, runtime and observation shape. It cannot prove your browser ran the script.",
        }
        check_id = browser.command(investigation_id, {"kind": "keep", "run": run["seq"]})["event"]["id"]
        detail = browser.reproduce(check_id)["check"]
        assert detail["execution"]["label"] == run["execution"]["label"]
        assert detail["record"]["observation"]["provenance"] == "reported by your browser"
        assert detail["reproductions"][-1]["place"] == "in your browser · Pyodide 314.0.7 (CPython 3.14.2)"
        assert detail["reproductions"][-1]["reproduced"] is True
    finally:
        browser.close()


def test_a_run_whose_stdout_nests_too_deeply_is_recorded_as_output_without_an_observation():
    browser = Browser()
    try:
        investigation_id = browser.open(TENANT)["investigation"]["id"]
        browser.command(investigation_id, {"kind": "skip_prediction"})
        prepared = browser.client.post(
            f"/api/investigations/{investigation_id}/runs/prepare",
            json={"check": "two_tenants", "view": browser.view_of(investigation_id)},
        ).json()
        execution = native.execution(prepared["script"])
        execution["result"] = {"kind": "exited", "exit_status": 0, "stdout": "[" * 16_000, "stderr": ""}
        run = latest_run(browser.command(investigation_id, {"kind": "run", "check": "two_tenants", "execution": execution}))
        assert run["outcome"]["status"] == "harness_failure"
        assert run["outcome"]["kind"] == "invalid_output"
    finally:
        browser.close()
