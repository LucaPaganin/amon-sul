"""Travelpayouts Data API (prezzi in cache Aviasales). Serie separata da Google (CLAUDE.md §6).

Endpoint: GET /aviasales/v3/prices_for_dates (documentazione ufficiale). Il formato di
risposta in tests/fixtures/travelpayouts_prices_for_dates.json è costruito dalla
documentazione, NON catturato dal vivo. Risposte reali (catturate da Luca il 2026-11-29):
travelpayouts_MIL_SEL_2027-03.json (4 offerte) e travelpayouts_MXP_ICN_2027-09_empty.json.
Nota: nelle risposte reali mancano return_at e found_at e duration_back è 0, cioè i prezzi
possono essere di sola andata: da verificare sul primo run.
"""

from __future__ import annotations

import logging
import os

import httpx

ENDPOINT = "prices_for_dates"
URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
LIMIT = 1000
log = logging.getLogger("amon_sul")


def parse_response(payload: dict, origin: str, destination: str) -> list[dict]:
    rows = []
    for d in payload.get("data") or []:
        rows.append(
            {
                "origin": origin,  # codici della query (la risposta può dare città)
                "destination": destination,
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


def _marker_row(origin: str, destination: str, month: str, status: str, error: str) -> dict:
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
        "status": status,
        "error": error[:300],
    }


def error_row(origin: str, destination: str, month: str, error: str) -> dict:
    return _marker_row(origin, destination, month, "error", error)


def empty_row(origin: str, destination: str, month: str) -> dict:
    """Query riuscita ma senza offerte in cache: è un dato (SPEC §5), non un buco."""
    return _marker_row(origin, destination, month, "empty", "")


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
                    "limit": LIMIT,
                },
                headers={"X-Access-Token": self._token},
            )
            r.raise_for_status()
            payload = r.json()
            if not payload.get("success", True):
                return [error_row(origin, destination, month, f"api: {payload.get('error')}")]
            rows = parse_response(payload, origin, destination)
            if len(rows) >= LIMIT:
                log.warning(
                    "travelpayouts %s-%s %s: %d offerte = limit, possibile troncamento",
                    origin,
                    destination,
                    month,
                    len(rows),
                )
            return rows
        except httpx.HTTPStatusError as e:
            # niente str(e): il messaggio di httpx contiene l'URL completo
            return [error_row(origin, destination, month, f"HTTP {e.response.status_code}")]
        except Exception as e:  # noqa: BLE001
            return [error_row(origin, destination, month, type(e).__name__)]
