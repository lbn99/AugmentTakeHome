from datetime import datetime, timezone

import pytest

from app.store import Store

WHEN = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_create_fund_stores_a_positive_unit_fund():
    store = Store()
    fund = store.create_fund("  Acme SPV  ", 100)
    assert fund.id == 1
    assert fund.name == "Acme SPV"
    assert fund.total_units == 100
    assert store.get_fund(fund.id) == fund
    assert store.get_fund(99) is None


def test_create_fund_rejects_a_blank_name_or_non_positive_units():
    store = Store()
    with pytest.raises(ValueError):
        store.create_fund("   ", 10)
    with pytest.raises(ValueError):
        store.create_fund("Acme SPV", 0)
    with pytest.raises(ValueError):
        store.create_fund("Acme SPV", True)
    assert store.funds() == ()


def test_funds_returns_funds_in_id_order():
    store = Store()
    first = store.create_fund("Acme SPV", 10)
    second = store.create_fund("Beta SPV", 20)
    assert store.funds() == (first, second)


def test_create_investor_stores_a_named_investor():
    store = Store()
    investor = store.create_investor("  Ada  ")
    assert investor.id == 1
    assert investor.name == "Ada"
    assert store.get_investor(investor.id) == investor
    assert store.get_investor(99) is None


def test_create_investor_rejects_a_blank_name():
    store = Store()
    with pytest.raises(ValueError):
        store.create_investor("  ")
    assert store.get_investor(1) is None


def test_append_event_records_an_issue_transfer_and_redemption():
    store = Store()
    fund = store.create_fund("Acme SPV", 100)
    ada = store.create_investor("Ada")
    grace = store.create_investor("Grace")

    issued = store.append_event(fund.id, "issue", 40, WHEN, to_investor_id=ada.id, notes="close")
    moved = store.append_event(
        fund.id,
        "transfer",
        10,
        WHEN,
        from_investor_id=ada.id,
        to_investor_id=grace.id,
    )
    returned = store.append_event(fund.id, "redemption", 5, "", from_investor_id=grace.id)

    assert issued.notes == "close"
    assert issued.recorded_at.tzinfo is not None
    assert moved.from_investor_id == ada.id
    assert returned.occurred_at == returned.recorded_at.isoformat()
    assert [event.id for event in store.events_for(fund.id)] == [1, 2, 3]


def test_append_event_rejects_unknown_records_and_bad_shapes():
    store = Store()
    fund = store.create_fund("Acme SPV", 100)
    ada = store.create_investor("Ada")

    with pytest.raises(KeyError):
        store.append_event(99, "issue", 1, WHEN, to_investor_id=ada.id)
    with pytest.raises(KeyError):
        store.append_event(fund.id, "issue", 1, WHEN, to_investor_id=99)
    with pytest.raises(ValueError):
        store.append_event(fund.id, "issue", 1, WHEN)
    with pytest.raises(ValueError):
        store.append_event(fund.id, "issue", 0, WHEN, to_investor_id=ada.id)
    with pytest.raises(ValueError):
        store.append_event(fund.id, "issue", 1, WHEN, to_investor_id=ada.id, notes=12)
    with pytest.raises(ValueError):
        store.append_event(fund.id, "issue", 1, 123, to_investor_id=ada.id)
    assert store.events_for(fund.id) == ()


def test_events_for_returns_only_that_funds_events():
    store = Store()
    acme = store.create_fund("Acme SPV", 10)
    beta = store.create_fund("Beta SPV", 10)
    ada = store.create_investor("Ada")
    store.append_event(acme.id, "issue", 1, WHEN, to_investor_id=ada.id)
    store.append_event(beta.id, "issue", 2, WHEN, to_investor_id=ada.id)
    assert [event.fund_id for event in store.events_for(acme.id)] == [acme.id]
    assert store.events_for(99) == ()
