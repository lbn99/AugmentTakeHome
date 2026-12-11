from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, current_app, jsonify, request

from app.ledger import (
    InvestorFunds,
    NotFound,
    Ownership,
    OwnershipEvent,
    Rejected,
    funds_for_investor,
    issue,
    ownership,
    redeem,
    transfer,
)
from app.store import Fund, Investor, Store

bp = Blueprint("main", __name__)

'''
API endpoints
'''
@bp.get("/")
def index():
    return jsonify({"message": "Flask backend is running"})


@bp.get("/health")
def health():
    return jsonify({"status": "ok"})


@bp.post("/funds")
def create_fund():
    body = _body()
    fund = _store().create_fund(_required(body, "name"), _required(body, "total_units"))
    return jsonify(_fund_json(fund)), 201


@bp.post("/investors")
def create_investor():
    body = _body()
    investor = _store().create_investor(_required(body, "name"))
    return jsonify(_investor_json(investor)), 201


@bp.get("/investors/<int:investor_id>/funds")
def get_investor_funds(investor_id: int):
    return jsonify(_investor_funds_json(funds_for_investor(_store(), investor_id)))


@bp.post("/funds/<int:fund_id>/issuances")
def create_issuance(fund_id: int):
    body = _body()
    event = issue(
        _store(),
        fund_id,
        _required(body, "investor_id"),
        _required(body, "units"),
        body.get("occurred_at"),
        notes=_notes(body),
    )
    return jsonify(_event_json(event)), 201


@bp.post("/funds/<int:fund_id>/transfers")
def create_transfer(fund_id: int):
    body = _body()
    event = transfer(
        _store(),
        fund_id,
        _required(body, "from_investor_id"),
        _required(body, "to_investor_id"),
        _required(body, "units"),
        body.get("occurred_at"),
        notes=_notes(body),
    )
    return jsonify(_event_json(event)), 201


@bp.post("/funds/<int:fund_id>/redemptions")
def create_redemption(fund_id: int):
    body = _body()
    event = redeem(
        _store(),
        fund_id,
        _required(body, "investor_id"),
        _required(body, "units"),
        body.get("occurred_at"),
        notes=_notes(body),
    )
    return jsonify(_event_json(event)), 201


@bp.get("/funds/<int:fund_id>/ownership")
def get_ownership(fund_id: int):
    return jsonify(_ownership_json(ownership(_store(), fund_id)))


@bp.get("/funds/<int:fund_id>/events")
def get_events(fund_id: int):
    store = _store()
    if store.get_fund(fund_id) is None:
        raise NotFound(f"unknown fund {fund_id}")
    return jsonify([_event_json(event) for event in store.events_for(fund_id)])

'''
Helper functions
'''
@bp.errorhandler(NotFound)
def not_found(error: NotFound):
    return jsonify({"error": str(error)}), 404


@bp.errorhandler(Rejected)
def rejected(error: Rejected):
    return jsonify({"error": str(error)}), 400


@bp.errorhandler(ValueError)
def invalid(error: ValueError):
    return jsonify({"error": str(error)}), 400


# The in-memory store attached to this app. Tests pass their own store in.
def _store() -> Store:
    return current_app.extensions["store"]


# The JSON object from the request, or a 400 if the body is missing or not an object.
def _body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise Rejected("request body must be a JSON object")
    return body


# A required field from the body, or a 400 naming the missing key.
def _required(body: dict, key: str):
    if key not in body:
        raise Rejected(f"{key} is required")
    return body[key]


# Optional event notes. Omitted notes are stored as an empty string.
def _notes(body: dict) -> str:
    if "notes" not in body:
        return ""
    return body["notes"]


# Fund fields returned to the client.
def _fund_json(fund: Fund) -> dict:
    return {"id": fund.id, "name": fund.name, "total_units": fund.total_units}


# Investor fields returned to the client.
def _investor_json(investor: Investor) -> dict:
    return {"id": investor.id, "name": investor.name}


# Funds this investor still holds, with the current unit count in each.
def _investor_funds_json(positions: InvestorFunds) -> dict:
    return {
        "investor_id": positions.investor_id,
        "name": positions.name,
        "funds": [
            {"fund_id": fund.fund_id, "name": fund.name, "units": fund.units}
            for fund in positions.funds
        ],
    }


# One ledger event, including when it happened and when it was recorded.
def _event_json(event: OwnershipEvent) -> dict:
    return {
        "id": event.id,
        "fund_id": event.fund_id,
        "event_type": event.event_type,
        "units": event.units,
        "from_investor_id": event.from_investor_id,
        "to_investor_id": event.to_investor_id,
        "occurred_at": event.occurred_at,
        "recorded_at": event.recorded_at.isoformat(),
        "notes": event.notes,
    }


# Current cap table: unissued units plus each holder's units and percent of the fund.
def _ownership_json(snapshot: Ownership) -> dict:
    return {
        "fund_id": snapshot.fund_id,
        "total_units": snapshot.total_units,
        "unissued_units": snapshot.unissued_units,
        "holdings": [
            {
                "investor_id": holding.investor_id,
                "name": holding.name,
                "units": holding.units,
                "percent": _percent(holding.units, snapshot.total_units),
            }
            for holding in snapshot.holdings
        ],
    }


# Share of the fund's fixed unit total, rounded to two decimal places.
def _percent(units: int, total_units: int) -> float:
    return float(
        (Decimal(units) / Decimal(total_units) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    )
