# AugmentTakeHome

A small system of record for fund ownership. A fund is created with a fixed number of whole units. Those units start unissued. Investors receive them through an issuance, move them with a transfer, or return them to the fund with a redemption. Current ownership is derived from that event history.

## Build

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## Run

```bash
.venv/bin/python run.py
```

The API listens on `http://127.0.0.1:5000`. State is in memory and clears when the process stops.

## Test

```bash
.venv/bin/pytest
```

## Walkthrough

Create a fund and two investors:

```bash
curl -s -X POST http://127.0.0.1:5000/funds \
  -H 'Content-Type: application/json' \
  -d '{"name":"Acme SPV","total_units":100}'

curl -s -X POST http://127.0.0.1:5000/investors \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada"}'

curl -s -X POST http://127.0.0.1:5000/investors \
  -H 'Content-Type: application/json' \
  -d '{"name":"Grace"}'
```

Issue units to Ada, then transfer 10 of them to Grace. `occurred_at` is optional; when it is omitted, null, or blank, the server uses the current UTC time. `notes` is optional and defaults to an empty string.

```bash
curl -s -X POST http://127.0.0.1:5000/funds/1/issuances \
  -H 'Content-Type: application/json' \
  -d '{"investor_id":1,"units":60,"occurred_at":"2026-01-01T00:00:00","notes":"initial close"}'

curl -s -X POST http://127.0.0.1:5000/funds/1/transfers \
  -H 'Content-Type: application/json' \
  -d '{"from_investor_id":1,"to_investor_id":2,"units":10,"occurred_at":"2026-02-01T00:00:00"}'
```

Ada holds 50 units, Grace holds 10, and 40 remain unissued:

```bash
curl -s http://127.0.0.1:5000/funds/1/ownership
curl -s http://127.0.0.1:5000/funds/1/events
curl -s http://127.0.0.1:5000/investors/1/funds
```

Other commands:

- `POST /funds/<id>/redemptions` with `investor_id` and `units` returns units to the unissued pool.
- An unknown fund or investor returns `404`. Issuing or transferring more units than are available returns `400`.
- Events are not edited. A mistaken transfer is corrected by another transfer. A mistaken issuance is corrected by a redemption. `notes` can say why.

## Scope

This version keeps whole units and an append-only in-memory ledger. Prices are left out because the exercise is about trusting who owns a fund, not what they paid. Also left out: distributions, tax documents, regulatory exports, fractional units, share classes, a database, authentication, a UI, and deployment.
