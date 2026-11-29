"""Adapter sottile per l'actor Apify `clearpath/google-flights-scraper`.

Tutto l'accesso all'actor passa da qui (CLAUDE.md). `parse_items` è pura e testata su
fixture reali; `ApifySource.search` è l'unico punto con I/O di rete.

Note misurate (M0, 2026-11-28): l'actor ha un input nativo `adults` (nessun `flightUrl`
da costruire); `priceHistory` è restituito solo nelle ricerche a 1 adulto; una data oltre
~330 giorni fa fallire il run (exit 1 dopo ~60 s) invece di restituire un errore.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any, Protocol

from amon_sul.config import Config, SearchSpec

ACTOR_ID = "clearpath/google-flights-scraper"


@dataclass
class Itinerary:
    rank: int
    itinerary_id: str
    price_total_eur: float
    price_per_pax_eur: float
    airline_code: str
    flight_numbers: str
    operated_by: str
    stops: int
    layovers_min: str
    min_layover_min: int | None
    layover_airports: str
    duration_min: int | None
    legroom: str
    is_best: bool
    passes_filters: bool


@dataclass
class ParsedSearch:
    status: str  # ok | empty | error
    error: str = ""
    flights_available: int | None = None
    price_low: float | None = None
    price_high: float | None = None
    typical_low: float | None = None
    typical_high: float | None = None
    itineraries: list[Itinerary] = field(default_factory=list)
    price_history: list[tuple[str, float]] = field(default_factory=list)


class FlightSource(Protocol):
    def search(self, spec: SearchSpec) -> tuple[list[dict], str]:
        """Ritorna (items grezzi, errore). Errore non vuoto => ricerca fallita."""


def passes_filters(spec_origin: str, layovers: list[int], stops: int, cfg: Config) -> bool:
    """Filtro sugli scali (minimo ed eventuale massimo), applicato da noi (SPEC §4.1).

    Valutato anche in lettura (site_build, alerts) sui dati salvati, così una modifica
    alla regola vale per lo storico senza riscrivere i CSV (dati append-only).
    """
    if stops == 0:
        return True
    minimum = cfg.min_layover.get(spec_origin)
    maximum = cfg.max_layover.get(spec_origin)
    if minimum is None and maximum is None:
        return True
    if not layovers:
        return False
    return (minimum is None or min(layovers) >= minimum) and (
        maximum is None or max(layovers) <= maximum
    )


def itinerary_passes(it: dict, origin: str, cfg: Config) -> bool:
    """Come passes_filters, ma su una riga salvata di itineraries (valutazione in lettura)."""
    lay = [int(m) for m in it["layovers_min"].split("|") if m]
    return passes_filters(origin, lay, int(it["stops"] or 0), cfg)


def parse_items(items: list[dict], spec: SearchSpec, cfg: Config) -> ParsedSearch:
    searches = [i for i in items if i.get("recordType") == "search"]
    flights = [i for i in items if i.get("recordType") == "flight"]
    if not searches:
        return ParsedSearch("error", "no_search_record")
    s = searches[0]
    if s.get("currency") != cfg.currency:
        return ParsedSearch("error", f"unexpected_currency:{s.get('currency')}")
    parsed = ParsedSearch(
        "ok" if flights else "empty",
        flights_available=s.get("flightsAvailable"),
        price_low=s.get("priceLow"),
        price_high=s.get("priceHigh"),
        typical_low=s.get("typicalPriceLow"),
        typical_high=s.get("typicalPriceHigh"),
        price_history=[(h["date"], h["price"]) for h in s.get("priceHistory") or []],
    )
    for rank, f in enumerate(flights[: cfg.top_n], start=1):
        legs = f.get("legs") or []
        lay = [int(x["durationMinutes"]) for x in f.get("layovers") or []]
        parsed.itineraries.append(
            Itinerary(
                rank=rank,
                itinerary_id=f.get("itineraryId") or "",
                price_total_eur=f["price"],
                price_per_pax_eur=f["pricePerPassenger"],
                airline_code=f.get("airlineCode") or "",
                flight_numbers="|".join(
                    f"{leg.get('airlineCode', '')}{leg.get('flightNumber', '')}" for leg in legs
                ),
                operated_by="|".join(
                    sorted({leg["operatedBy"] for leg in legs if leg.get("operatedBy")})
                ),
                stops=int(f.get("stops") or 0),
                layovers_min="|".join(map(str, lay)),
                min_layover_min=min(lay) if lay else None,
                layover_airports="|".join(x.get("airport", "") for x in f.get("layovers") or []),
                duration_min=f.get("durationMinutes"),
                legroom="|".join(str(leg.get("legroom") or "") for leg in legs),
                is_best=bool(f.get("isBestFlight")),
                passes_filters=passes_filters(spec.origin, lay, int(f.get("stops") or 0), cfg),
            )
        )
    return parsed


def build_run_input(spec: SearchSpec, cfg: Config) -> dict[str, Any]:
    return {
        "origin": spec.origin,
        "destination": spec.destination,
        "departureDate": spec.departure.isoformat(),
        "returnDate": spec.return_date.isoformat(),
        "adults": spec.adults,
        "cabinClass": spec.cabin,
        "maxStops": spec.max_stops,
        "maxResults": cfg.top_n,
        "currency": cfg.currency,
        "market": cfg.market,
        "language": cfg.language,
    }


class ApifySource:
    def __init__(self, cfg: Config, token: str | None = None, timeout_secs: int = 120):
        from apify_client import ApifyClient

        token = token or os.environ.get("APIFY_TOKEN")
        if not token:
            raise RuntimeError("APIFY_TOKEN mancante")
        self._client = ApifyClient(token)
        self._cfg = cfg
        self._timeout = timeout_secs

    def search(self, spec: SearchSpec) -> tuple[list[dict], str]:
        try:
            run = self._client.actor(ACTOR_ID).call(
                run_input=build_run_input(spec, self._cfg),
                run_timeout=timedelta(seconds=self._timeout),
                max_total_charge_usd=Decimal("0.05"),  # tetto di sicurezza per singola ricerca
                logger=None,
            )
            status = str(getattr(run, "status", None) or "none")
            if run is None or not status.endswith("SUCCEEDED"):
                return [], f"actor_run_{status.split('.')[-1]}".lower()
            items = self._client.dataset(run.default_dataset_id).list_items().items
            return [dict(i) for i in items], ""
        except Exception as e:  # noqa: BLE001 - ogni errore diventa una riga status=error
            return [], f"{type(e).__name__}: {e}"[:300]
