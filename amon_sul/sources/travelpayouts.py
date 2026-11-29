"""Adapter Travelpayouts Data API (aviasales/v3/prices_for_dates).

Prezzi in cache da ricerche di utenti Aviasales: serie separata da Google Flights.
Il token arriva solo da env (TRAVELPAYOUTS_TOKEN).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

ENDPOINT_NAME = "prices_for_dates"
URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


class TravelpayoutsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Offer:
    origin: str
    destination: str
    departure_date: str  # YYYY-MM-DD
    return_date: str  # YYYY-MM-DD o ""
    price_eur: float
    airline: str
    transfers: int | None
    found_at: str  # il v3 non sempre lo espone: "" se assente


def _date(value: str | None) -> str:
    return value[:10] if value else ""


def parse_response(payload: dict) -> list[Offer]:
    """Converte la risposta JSON in offerte, ordinate in modo deterministico."""
    if not payload.get("success", False):
        raise TravelpayoutsError(f"risposta non riuscita: {payload.get('error', payload)!r}")
    offers = []
    for item in payload.get("data", []):
        transfers = item.get("transfers")
        offers.append(
            Offer(
                origin=item["origin"],
                destination=item["destination"],
                departure_date=_date(item.get("departure_at")),
                return_date=_date(item.get("return_at")),
                price_eur=float(item["price"]),
                airline=item.get("airline", ""),
                transfers=int(transfers) if transfers is not None else None,
                found_at=item.get("found_at", "") or "",
            )
        )
    offers.sort(key=lambda o: (o.departure_date, o.return_date, o.price_eur, o.airline))
    return offers


def fetch_month(
    origin: str,
    destination: str,
    month: str,
    *,
    currency: str = "eur",
    market: str = "it",
    limit: int = 1000,
    token: str | None = None,
    client: httpx.Client | None = None,
) -> list[Offer]:
    token = token or os.environ.get("TRAVELPAYOUTS_TOKEN")
    if not token:
        raise TravelpayoutsError("TRAVELPAYOUTS_TOKEN mancante")
    params = {
        "origin": origin,
        "destination": destination,
        "departure_at": month,
        "one_way": "false",
        "currency": currency.lower(),
        "market": market,
        "sorting": "price",
        "unique": "false",
        "limit": limit,
    }
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        resp = client.get(URL, params=params, headers={"X-Access-Token": token})
        resp.raise_for_status()
        return parse_response(resp.json())
    except httpx.HTTPError as exc:
        # non includere l'URL/headers: niente segreti nei log
        if isinstance(exc, httpx.HTTPStatusError):
            raise TravelpayoutsError(f"errore HTTP {exc.response.status_code}") from exc
        raise TravelpayoutsError(f"errore HTTP: {type(exc).__name__}") from exc
    finally:
        if own:
            client.close()
