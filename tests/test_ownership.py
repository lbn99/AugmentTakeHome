import pytest

from app import create_app

WHEN = "2026-01-01T00:00:00"


@pytest.fixture
def client():
    return create_app().test_client()


def test_index_and_health_respond(client):
    assert client.get("/").get_json() == {"message": "Flask backend is running"}
    assert client.get("/health").get_json() == {"status": "ok"}


def test_invalid_fund_name_is_rejected(client):
    response = client.post("/funds", json={"name": "  ", "total_units": 10})
    assert response.status_code == 400
    assert "name" in response.get_json()["error"]


def test_create_app_uses_the_store_it_is_given():
    from app.store import Store

    store = Store()
    fund = store.create_fund("Acme SPV", 10)
    client = create_app(store).test_client()
    ownership = client.get(f"/funds/{fund.id}/ownership")
    assert ownership.status_code == 200
    assert ownership.get_json()["total_units"] == 10


def test_units_stay_conserved_across_issue_transfer_and_redemption(client):
    fund = _fund(client, total_units=100)
    ada = _investor(client, "Ada")
    grace = _investor(client, "Grace")

    assert _issue(client, fund, ada, 60).status_code == 201
    assert _issue(client, fund, grace, 40).status_code == 201
    assert _transfer(client, fund, ada, grace, 10).status_code == 201
    assert _redeem(client, fund, grace, 15).status_code == 201

    ownership = client.get(f"/funds/{fund['id']}/ownership").get_json()
    held = {holding["name"]: holding["units"] for holding in ownership["holdings"]}
    assert held == {"Ada": 50, "Grace": 35}
    assert ownership["unissued_units"] == 15
    assert sum(held.values()) + ownership["unissued_units"] == ownership["total_units"]
    assert len(client.get(f"/funds/{fund['id']}/events").get_json()) == 4


def test_over_issue_is_rejected_and_leaves_ownership_unchanged(client):
    fund = _fund(client, total_units=100)
    ada = _investor(client, "Ada")
    assert _issue(client, fund, ada, 100).status_code == 201

    rejected = _issue(client, fund, ada, 1)
    assert rejected.status_code == 400
    assert "unissued" in rejected.get_json()["error"]

    ownership = client.get(f"/funds/{fund['id']}/ownership").get_json()
    assert ownership["unissued_units"] == 0
    assert ownership["holdings"] == [
        {"investor_id": ada["id"], "name": "Ada", "units": 100, "percent": 100.0}
    ]


def test_oversell_is_rejected_and_leaves_ownership_unchanged(client):
    fund = _fund(client, total_units=100)
    ada = _investor(client, "Ada")
    grace = _investor(client, "Grace")
    assert _issue(client, fund, ada, 40).status_code == 201

    rejected = _transfer(client, fund, ada, grace, 41)
    assert rejected.status_code == 400
    assert "holds 40" in rejected.get_json()["error"]

    ownership = client.get(f"/funds/{fund['id']}/ownership").get_json()
    assert [holding["name"] for holding in ownership["holdings"]] == ["Ada"]
    assert ownership["holdings"][0]["units"] == 40
    assert ownership["unissued_units"] == 60


def test_redemption_returns_units_to_the_unissued_pool(client):
    fund = _fund(client, total_units=100)
    ada = _investor(client, "Ada")
    assert _issue(client, fund, ada, 40).status_code == 201

    assert _redeem(client, fund, ada, 15).status_code == 201
    ownership = client.get(f"/funds/{fund['id']}/ownership").get_json()
    assert ownership["holdings"][0]["units"] == 25
    assert ownership["holdings"][0]["percent"] == 25.0
    assert ownership["unissued_units"] == 75

    rejected = _redeem(client, fund, ada, 26)
    assert rejected.status_code == 400
    assert client.get(f"/funds/{fund['id']}/ownership").get_json()["unissued_units"] == 75


def test_cap_table_is_derived_from_event_history(client):
    fund = _fund(client, total_units=100)
    ada = _investor(client, "Ada")
    grace = _investor(client, "Grace")
    _issue(client, fund, ada, 60, notes="initial close")
    _transfer(client, fund, ada, grace, 10)

    events = client.get(f"/funds/{fund['id']}/events").get_json()
    assert [event["event_type"] for event in events] == ["issue", "transfer"]
    assert events[0]["notes"] == "initial close"
    assert events[1]["from_investor_id"] == ada["id"]
    assert events[1]["to_investor_id"] == grace["id"]

    ownership = client.get(f"/funds/{fund['id']}/ownership").get_json()
    assert [(holding["name"], holding["units"], holding["percent"]) for holding in ownership["holdings"]] == [
        ("Ada", 50, 50.0),
        ("Grace", 10, 10.0),
    ]


def test_unknown_fund_and_self_transfer_are_rejected(client):
    missing = client.get("/funds/99/ownership")
    assert missing.status_code == 404

    fund = _fund(client, total_units=10)
    ada = _investor(client, "Ada")
    _issue(client, fund, ada, 5)
    rejected = _transfer(client, fund, ada, ada, 1)
    assert rejected.status_code == 400


def test_investor_funds_lists_only_current_holdings(client):
    acme = _fund(client, name="Acme SPV", total_units=100)
    beta = _fund(client, name="Beta SPV", total_units=40)
    ada = _investor(client, "Ada")
    grace = _investor(client, "Grace")
    _issue(client, acme, ada, 60)
    _issue(client, beta, ada, 10)
    _transfer(client, acme, ada, grace, 60)
    _redeem(client, beta, ada, 10)

    held = client.get(f"/investors/{ada['id']}/funds")
    assert held.status_code == 200
    assert held.get_json()["funds"] == []

    grace_funds = client.get(f"/investors/{grace['id']}/funds").get_json()["funds"]
    assert grace_funds == [{"fund_id": acme["id"], "name": "Acme SPV", "units": 60}]


def test_omitted_occurred_at_defaults_to_the_recorded_time(client):
    fund = _fund(client, total_units=10)
    ada = _investor(client, "Ada")
    response = client.post(
        f"/funds/{fund['id']}/issuances",
        json={"investor_id": ada["id"], "units": 4},
    )
    assert response.status_code == 201
    event = response.get_json()
    assert event["occurred_at"] == event["recorded_at"]


def _fund(client, name="Acme SPV", total_units=100):
    response = client.post("/funds", json={"name": name, "total_units": total_units})
    assert response.status_code == 201
    return response.get_json()


def _investor(client, name):
    response = client.post("/investors", json={"name": name})
    assert response.status_code == 201
    return response.get_json()


def _issue(client, fund, investor, units, notes=""):
    body = {
        "investor_id": investor["id"],
        "units": units,
        "occurred_at": WHEN,
    }
    if notes:
        body["notes"] = notes
    return client.post(f"/funds/{fund['id']}/issuances", json=body)


def _transfer(client, fund, seller, buyer, units):
    return client.post(
        f"/funds/{fund['id']}/transfers",
        json={
            "from_investor_id": seller["id"],
            "to_investor_id": buyer["id"],
            "units": units,
            "occurred_at": WHEN,
        },
    )


def _redeem(client, fund, investor, units):
    return client.post(
        f"/funds/{fund['id']}/redemptions",
        json={"investor_id": investor["id"], "units": units, "occurred_at": WHEN},
    )
