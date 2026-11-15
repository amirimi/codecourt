from tests.support.browser import Browser, delete_owners


CASE = "inference-request-cancellation"


def test_an_investigation_call_needs_an_account_but_every_other_step_stays_open_to_guests():
    guest = Browser()
    try:
        investigation_id = guest.open(CASE)["investigation"]["id"]
        guest.command(investigation_id, {"kind": "skip_prediction"})
        guest.run(investigation_id, "cancel")
        refused = guest.command(investigation_id, {"kind": "decide", "decision": "merge"}, expected=401)
        assert refused["detail"]["code"] == "sign_in_required"
        run = guest.get(f"/api/investigations/{investigation_id}").json()["investigation"]["runs"][-1]
        guest.command(investigation_id, {"kind": "keep", "run": run["seq"]})
        guest.sign_in("caller-subject", keep=True)
        decided = guest.command(investigation_id, {"kind": "decide", "decision": "request_changes"})
        assert decided["investigation"]["call"]["status"] == "current"
    finally:
        delete_owners(guest.owner_id)
