"""Travelpayouts Data API (prezzi in cache Aviasales). Serie separata da Google (CLAUDE.md §6).

Endpoint: GET /aviasales/v3/prices_for_dates (documentazione ufficiale). Il formato di
risposta in tests/fixtures/travelpayouts_prices_for_dates.json è costruito dalla
documentazione, NON catturato dal vivo (nessun token disponibile in sviluppo).
"""

from __future__ import annotations

import os

import httpx

ENDPOINT = "prices_for_dates"
URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


def parse_response(payload: dict, origin: str, destination: str) -> list[dict]:
    rows = []
    for d in payload.get("data") or []:
        rows.append(
            {
                "origin": d.get("origin") or origin,
                "destination": d.get("destination") or destination,
                "departure_date": (d.get("departure_at") or "")[:10],
                "return_date": (d.get("return_at") or "")[:10],
                "price_eur": d.get("price"),
                "airline": d.get("airline") or "",
                "transfers": d.get("transfers"),
                "found_at": d.get("found_at") or "",
                "endpoint": ENDPOINT,
                "status": "ok",
                "error": "",
            }
        )
    return rows


def error_row(origin: str, destination: str, month: str, error: str) -> dict:
    return {
        "origin": origin,
        "destination": destination,
        "departure_date": month,
        "return_date": "",
        "price_eur": "",
        "airline": "",
        "transfers": "",
        "found_at": "",
        "endpoint": ENDPOINT,
        "status": "error",
        "error": error[:300],
    }


class TravelpayoutsSource:
    def __init__(self, token: str | None = None, client: httpx.Client | None = None):
        self._token = token or os.environ.get("TRAVELPAYOUTS_TOKEN")
        if not self._token:
            raise RuntimeError("TRAVELPAYOUTS_TOKEN mancante")
        self._client = client or httpx.Client(timeout=30)

    def month(self, origin: str, destination: str, month: str, stay_days: int) -> list[dict]:
        """Prezzi (andata e ritorno) per un mese di partenza; ritorna righe o riga error."""
        try:
            r = self._client.get(
                URL,
                params={
                    "origin": origin,
                    "destination": destination,
                    "departure_at": month,
                    "one_way": "false",
                    "unique": "false",
                    "sorting": "price",
                    "direction": "1",
                    "currency": "eur",
                    "limit": 1000,
                    "token": self._token,
                },
            )
            r.raise_for_status()
            payload = r.json()
            if not payload.get("success", True):
                return [error_row(origin, destination, month, f"api: {payload.get('error')}")]
            return parse_response(payload, origin, destination)
        except Exception as e:  # noqa: BLE001
            return [error_row(origin, destination, month, f"{type(e).__name__}: {e}")]
