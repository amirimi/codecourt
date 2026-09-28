import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"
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


class Browser:
    def __init__(self) -> None:
        self.session_id = str(uuid4())
        self.client = httpx.Client(base_url=BASE_URL, cookies={COOKIE: self.session_id}, timeout=30)
        deadline = time.monotonic() + 10
        while True:
            try:
                self.client.get("/api/home").raise_for_status()
                break
            except httpx.ConnectError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)

    def open(self) -> dict:
        response = self.client.get(f"/api/cases/{CASE}/investigation")
        response.raise_for_status()
        return response.json()

    def command(self, investigation_id: str, body: dict, expected: int = 200) -> dict:
        response = self.client.post(f"/api/investigations/{investigation_id}/commands", json=body)
        assert response.status_code == expected, response.text
        return response.json()

    def close(self) -> None:
        with psycopg.connect(database_url()) as connection:
            connection.execute("DELETE FROM sessions WHERE id = %s", (self.session_id,))
        self.client.close()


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
    try:
        investigation_id = browser.open()["investigation"]["id"]
        browser.command(investigation_id, {"kind": "run", "check": "cancel"}, expected=409)

        payload = browser.command(investigation_id, {"kind": "predict", "expectation": "unsure", "confidence": 1})
        prediction = payload["investigation"]["prediction"]
        assert prediction["label"] == "Can't tell yet"
        assert prediction["confidence_label"] == "Guessing"

        normal = latest_run(browser.command(investigation_id, {"kind": "run", "check": "normal"}))
        assert normal["outcome"]["versions"]["proposed"]["value"] == "answer"
        assert normal["outcome"]["versions"]["comparison"]["value"] == "answer"
        assert normal["interpretation"]["status"] == "unresolved"
        assert normal["interpretation"]["versions_differ"] is False

        payload = browser.command(investigation_id, {"kind": "run", "check": "cancel"})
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

        listed = browser.client.get("/api/checks").json()["checks"]
        assert [check["id"] for check in listed] == [check_id]
        assert listed[0]["status"] == "contradicted"
        assert listed[0]["stale_reasons"] == []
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
            "at": payload["investigation"]["prediction"]["at"],
        }
        browser.command(investigation_id, {"kind": "predict", "expectation": "cancelled"}, expected=409)
        assert latest_run(browser.command(investigation_id, {"kind": "run", "check": "cancel"}))["interpretation"][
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
        first = latest_run(browser.command(investigation_id, {"kind": "run", "check": "cancel"}))

        rejected = browser.client.post(
            f"/api/investigations/{investigation_id}/commands",
            json={"kind": "edit", "source": "async def run_request(worker, audit):\n    import os\n"},
        )
        assert rejected.status_code == 422
        assert rejected.json()["detail"] == "Line 2 uses Import, which this check does not run."

        payload = browser.command(investigation_id, {"kind": "edit", "source": EDIT_WITH_TYPO})
        assert payload["investigation"]["current"]["edited"] is True
        assert payload["investigation"]["runs"][0]["stale_reasons"] == ["The code under review changed after this run."]

        failed = latest_run(browser.command(investigation_id, {"kind": "run", "check": "cancel"}))
        assert failed["outcome"]["versions"]["proposed"]["request"] == "raised"
        assert failed["interpretation"]["status"] == "unresolved"
        assert "NameError" in failed["interpretation"]["reason"]
        browser.command(investigation_id, {"kind": "keep", "run": first["seq"]}, expected=409)

        browser.command(investigation_id, {"kind": "edit", "source": EDIT_THAT_AWAITS})
        fixed = latest_run(browser.command(investigation_id, {"kind": "run", "check": "cancel"}))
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
        run = latest_run(browser.command(investigation_id, {"kind": "run", "check": "cancel"}))
        check_id = browser.command(investigation_id, {"kind": "keep", "run": run["seq"]})["event"]["id"]

        detail = browser.client.get(f"/api/checks/{check_id}").json()["check"]
        record = detail["record"]
        assert record["prediction"]["label"] == "The worker keeps running"
        assert record["observation"]["provenance"] == "recorded execution"
        assert record["interpretation"]["status"] == "contradicted"
        assert detail["investigation_url"] == f"/investigate/{CASE}?investigation={investigation_id}"

        reproduced = browser.client.post(f"/api/checks/{check_id}/reproduce").json()["check"]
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
        assert stale["stale_reasons"] == ["The code under review changed after this run."]
        assert stale["record"] == record
        assert browser.client.post(f"/api/checks/{check_id}/reproduce").json()["check"]["reproductions"][-1][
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
