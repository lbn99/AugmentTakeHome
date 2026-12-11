from datetime import datetime, timezone

import pytest

from app.ledger import NotFound, Rejected, funds_for_investor, issue, ownership, redeem, transfer
from app.store import Store

WHEN = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _books():
    store = Store()
    fund = store.create_fund("Acme SPV", 100)
    ada = store.create_investor("Ada")
    grace = store.create_investor("Grace")
    return store, fund, ada, grace


def test_issue_moves_units_from_the_unissued_pool():
    store, fund, ada, _grace = _books()
    event = issue(store, fund.id, ada.id, 40, WHEN)
    assert event.event_type == "issue"
    assert event.to_investor_id == ada.id
    snapshot = ownership(store, fund.id)
    assert snapshot.unissued_units == 60
    assert snapshot.holdings[0].units == 40


def test_issue_rejects_an_over_issue_or_unknown_record():
    store, fund, ada, _grace = _books()
    issue(store, fund.id, ada.id, 100, WHEN)
    with pytest.raises(Rejected):
        issue(store, fund.id, ada.id, 1, WHEN)
    with pytest.raises(NotFound):
        issue(store, 99, ada.id, 1, WHEN)
    with pytest.raises(NotFound):
        issue(store, fund.id, 99, 1, WHEN)
    with pytest.raises(Rejected):
        issue(store, fund.id, ada.id, 0, WHEN)
    assert ownership(store, fund.id).unissued_units == 0


def test_transfer_moves_units_between_investors():
    store, fund, ada, grace = _books()
    issue(store, fund.id, ada.id, 40, WHEN)
    event = transfer(store, fund.id, ada.id, grace.id, 10, WHEN, notes="sale")
    assert event.event_type == "transfer"
    assert event.notes == "sale"
    held = {holding.investor_id: holding.units for holding in ownership(store, fund.id).holdings}
    assert held == {ada.id: 30, grace.id: 10}


def test_transfer_rejects_an_oversell_or_a_self_transfer():
    store, fund, ada, grace = _books()
    issue(store, fund.id, ada.id, 40, WHEN)
    with pytest.raises(Rejected):
        transfer(store, fund.id, ada.id, grace.id, 41, WHEN)
    with pytest.raises(Rejected):
        transfer(store, fund.id, ada.id, ada.id, 1, WHEN)
    with pytest.raises(NotFound):
        transfer(store, fund.id, ada.id, 99, 1, WHEN)
    assert ownership(store, fund.id).holdings[0].units == 40


def test_redeem_returns_units_to_the_unissued_pool():
    store, fund, ada, _grace = _books()
    issue(store, fund.id, ada.id, 40, WHEN)
    event = redeem(store, fund.id, ada.id, 15, None)
    assert event.event_type == "redemption"
    assert event.occurred_at == event.recorded_at.isoformat()
    snapshot = ownership(store, fund.id)
    assert snapshot.holdings[0].units == 25
    assert snapshot.unissued_units == 75


def test_redeem_rejects_more_units_than_the_investor_holds():
    store, fund, ada, _grace = _books()
    issue(store, fund.id, ada.id, 40, WHEN)
    with pytest.raises(Rejected):
        redeem(store, fund.id, ada.id, 41, WHEN)
    with pytest.raises(NotFound):
        redeem(store, 99, ada.id, 1, WHEN)
    assert ownership(store, fund.id).unissued_units == 60


def test_ownership_rejects_an_unknown_fund():
    store, _fund, _ada, _grace = _books()
    with pytest.raises(NotFound):
        ownership(store, 99)


def test_funds_for_investor_lists_only_current_holdings():
    store = Store()
    acme = store.create_fund("Acme SPV", 100)
    beta = store.create_fund("Beta SPV", 40)
    ada = store.create_investor("Ada")
    grace = store.create_investor("Grace")
    issue(store, acme.id, ada.id, 60, WHEN)
    issue(store, beta.id, ada.id, 10, WHEN)
    transfer(store, acme.id, ada.id, grace.id, 60, WHEN)
    redeem(store, beta.id, ada.id, 10, WHEN)

    ada_funds = funds_for_investor(store, ada.id)
    assert ada_funds.name == "Ada"
    assert ada_funds.funds == ()
    grace_funds = funds_for_investor(store, grace.id)
    assert [(position.name, position.units) for position in grace_funds.funds] == [("Acme SPV", 60)]
    with pytest.raises(NotFound):
        funds_for_investor(store, 99)
