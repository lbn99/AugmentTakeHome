"""In-memory funds, investors, and an append-only ownership event list.

Records are frozen. The store has no update or delete methods. Ownership
rules (who can receive or give units) live in the ledger, which should hold
``store.lock`` across each check and append.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Literal

EventType = Literal["issue", "transfer", "redemption"]


@dataclass(frozen=True)
class Fund:
    id: int
    name: str
    total_units: int


@dataclass(frozen=True)
class Investor:
    id: int
    name: str


@dataclass(frozen=True)
class OwnershipEvent:
    id: int
    fund_id: int
    event_type: EventType
    units: int
    from_investor_id: int | None
    to_investor_id: int | None
    # Timezone awareness would be a good check to implement later for
    # transaction events that occur in different timezones.
    occurred_at: str
    recorded_at: datetime
    notes: str = ""


class Store:
    def __init__(self) -> None:
        self._funds: dict[int, Fund] = {}
        self._investors: dict[int, Investor] = {}
        self._events: list[OwnershipEvent] = []
        self._next_fund_id = 1
        self._next_investor_id = 1
        self._next_event_id = 1
        self.lock = Lock()

    def create_fund(self, name: str, total_units: int) -> Fund:
        cleaned = _required_name(name)
        units = _positive_int(total_units, "total_units")
        fund = Fund(id=self._next_fund_id, name=cleaned, total_units=units)
        self._funds[fund.id] = fund
        self._next_fund_id += 1
        return fund

    def get_fund(self, fund_id: int) -> Fund | None:
        return self._funds.get(fund_id)

    def funds(self) -> tuple[Fund, ...]:
        return tuple(self._funds[fund_id] for fund_id in sorted(self._funds))

    def create_investor(self, name: str) -> Investor:
        investor = Investor(id=self._next_investor_id, name=_required_name(name))
        self._investors[investor.id] = investor
        self._next_investor_id += 1
        return investor

    def get_investor(self, investor_id: int) -> Investor | None:
        return self._investors.get(investor_id)

    def append_event(
        self,
        fund_id: int,
        event_type: EventType,
        units: int,
        occurred_at: datetime | str | None = None,
        from_investor_id: int | None = None,
        to_investor_id: int | None = None,
        notes: str = "",
    ) -> OwnershipEvent:
        """Append one event. ``recorded_at`` is set here and cannot be chosen by the caller."""
        if self.get_fund(fund_id) is None:
            raise KeyError(f"unknown fund {fund_id}")
        _known_investor(self, from_investor_id)
        _known_investor(self, to_investor_id)
        _event_shape(event_type, from_investor_id, to_investor_id)

        recorded_at = datetime.now(timezone.utc)
        resolved_occurred_at = _occurred_at(occurred_at, recorded_at)

        event = OwnershipEvent(
            id=self._next_event_id,
            fund_id=fund_id,
            event_type=event_type,
            units=_positive_int(units, "units"),
            from_investor_id=from_investor_id,
            to_investor_id=to_investor_id,
            occurred_at=resolved_occurred_at,
            recorded_at=recorded_at,
            notes=_notes(notes),
        )
        self._events.append(event)
        self._next_event_id += 1
        return event

    def events_for(self, fund_id: int) -> tuple[OwnershipEvent, ...]:
        return tuple(event for event in self._events if event.fund_id == fund_id)


def _occurred_at(occurred_at: datetime | str | None, recorded_at: datetime) -> str:
    """Store every business time as an ISO-8601 string."""
    if occurred_at is None or (isinstance(occurred_at, str) and not occurred_at.strip()):
        return recorded_at.isoformat()
    if isinstance(occurred_at, datetime):
        return occurred_at.isoformat()
    if isinstance(occurred_at, str):
        try:
            return datetime.fromisoformat(occurred_at).isoformat()
        except ValueError:
            raise ValueError("occurred_at must be an ISO-8601 timestamp") from None
    raise ValueError("occurred_at must be a timestamp string or datetime")


def _notes(notes: str) -> str:
    # Minimal check: notes must be a string. This should have more robust
    # string checks to protect against potential security vulnerabilities.
    if not isinstance(notes, str):
        raise ValueError("notes must be a string")
    return notes


def _required_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("name must not be blank")
    return cleaned


def _positive_int(value: int, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _known_investor(store: Store, investor_id: int | None) -> None:
    if investor_id is not None and store.get_investor(investor_id) is None:
        raise KeyError(f"unknown investor {investor_id}")


def _event_shape(
    event_type: EventType,
    from_investor_id: int | None,
    to_investor_id: int | None,
) -> None:
    if event_type == "issue" and from_investor_id is None and to_investor_id is not None:
        return
    if event_type == "transfer" and from_investor_id is not None and to_investor_id is not None:
        return
    if event_type == "redemption" and from_investor_id is not None and to_investor_id is None:
        return
    raise ValueError(f"invalid endpoints for {event_type}")
