"""Ownership rules on top of the append-only store.

Current holdings are derived from events. Each issue, transfer, and
redemption holds ``store.lock`` across the balance check and the append.

Note: the current implementation calculates which investors own a fund and which 
funds an investor owns by iterating over the ledger. This is fine for small datasets
such as for this take-home, but would definitely need to be optimized for real-world,
larger datasets.
"""

from dataclasses import dataclass
from datetime import datetime

from app.store import OwnershipEvent, Store


class LedgerError(Exception):
    """A rejected ownership change or an unknown fund or investor."""


class NotFound(LedgerError):
    pass


class Rejected(LedgerError):
    """The change would break an ownership rule."""


@dataclass(frozen=True)
class Holding:
    investor_id: int
    name: str
    units: int


@dataclass(frozen=True)
class Ownership:
    fund_id: int
    total_units: int
    unissued_units: int
    holdings: tuple[Holding, ...]


@dataclass(frozen=True)
class FundPosition:
    fund_id: int
    name: str
    units: int


@dataclass(frozen=True)
class InvestorFunds:
    investor_id: int
    name: str
    funds: tuple[FundPosition, ...]


def ownership(store: Store, fund_id: int) -> Ownership:
    with store.lock:
        return _ownership(store, fund_id)


def funds_for_investor(store: Store, investor_id: int) -> InvestorFunds:
    with store.lock:
        investor = store.get_investor(investor_id)
        if investor is None:
            raise NotFound(f"unknown investor {investor_id}")
        positions = []
        for fund in store.funds():
            units = next(
                (holding.units for holding in _ownership(store, fund.id).holdings if holding.investor_id == investor_id),
                0,
            )
            if units > 0:
                positions.append(FundPosition(fund_id=fund.id, name=fund.name, units=units))
        return InvestorFunds(investor_id=investor.id, name=investor.name, funds=tuple(positions))


def issue(
    store: Store,
    fund_id: int,
    investor_id: int,
    units: int,
    occurred_at: datetime | str | None = None,
    notes: str = "",
) -> OwnershipEvent:
    with store.lock:
        _require_fund(store, fund_id)
        _require_investor(store, investor_id)
        amount = _positive_units(units)
        available = _ownership(store, fund_id).unissued_units
        if amount > available:
            raise Rejected(f"only {available} units remain unissued")
        return store.append_event(
            fund_id,
            "issue",
            amount,
            occurred_at,
            to_investor_id=investor_id,
            notes=notes,
        )


def transfer(
    store: Store,
    fund_id: int,
    from_investor_id: int,
    to_investor_id: int,
    units: int,
    occurred_at: datetime | str | None = None,
    notes: str = "",
) -> OwnershipEvent:
    with store.lock:
        _require_fund(store, fund_id)
        _require_investor(store, from_investor_id)
        _require_investor(store, to_investor_id)
        amount = _positive_units(units)
        if from_investor_id == to_investor_id:
            raise Rejected("a transfer must be between two different investors")
        _require_held(store, fund_id, from_investor_id, amount)
        return store.append_event(
            fund_id,
            "transfer",
            amount,
            occurred_at,
            from_investor_id=from_investor_id,
            to_investor_id=to_investor_id,
            notes=notes,
        )


def redeem(
    store: Store,
    fund_id: int,
    investor_id: int,
    units: int,
    occurred_at: datetime | str | None = None,
    notes: str = "",
) -> OwnershipEvent:
    with store.lock:
        _require_fund(store, fund_id)
        _require_investor(store, investor_id)
        amount = _positive_units(units)
        _require_held(store, fund_id, investor_id, amount)
        return store.append_event(
            fund_id,
            "redemption",
            amount,
            occurred_at,
            from_investor_id=investor_id,
            notes=notes,
        )


def _ownership(store: Store, fund_id: int) -> Ownership:
    fund = _require_fund(store, fund_id)
    balances: dict[int, int] = {}
    for event in store.events_for(fund_id):
        if event.to_investor_id is not None:
            balances[event.to_investor_id] = balances.get(event.to_investor_id, 0) + event.units
        if event.from_investor_id is not None:
            balances[event.from_investor_id] = balances.get(event.from_investor_id, 0) - event.units

    holdings: list[Holding] = []
    for investor_id, units in sorted(balances.items()):
        if units <= 0:
            continue
        investor = store.get_investor(investor_id)
        if investor is None:
            raise NotFound(f"unknown investor {investor_id}")
        holdings.append(Holding(investor_id=investor_id, name=investor.name, units=units))
    held = sum(holding.units for holding in holdings)
    return Ownership(
        fund_id=fund.id,
        total_units=fund.total_units,
        unissued_units=fund.total_units - held,
        holdings=tuple(holdings),
    )


def _require_held(store: Store, fund_id: int, investor_id: int, units: int) -> None:
    held = next(
        (holding.units for holding in _ownership(store, fund_id).holdings if holding.investor_id == investor_id),
        0,
    )
    if units > held:
        raise Rejected(f"investor {investor_id} holds {held} units")


def _require_fund(store: Store, fund_id: int):
    fund = store.get_fund(fund_id)
    if fund is None:
        raise NotFound(f"unknown fund {fund_id}")
    return fund


def _require_investor(store: Store, investor_id: int) -> None:
    if store.get_investor(investor_id) is None:
        raise NotFound(f"unknown investor {investor_id}")


def _positive_units(units: int) -> int:
    if type(units) is not int or units <= 0:
        raise Rejected("units must be a positive integer")
    return units

