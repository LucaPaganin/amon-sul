"""Scrittura CSV append-only partizionati per mese, idempotenza, raw json.gz (SPEC §5)."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from amon_sul import SCHEMA_VERSION
from amon_sul.config import SearchSpec
from amon_sul.sources.apify import ParsedSearch

SOURCE = "apify_google_flights"
BEYOND_HORIZON = "beyond_horizon"
PAST_DEPARTURE = "past_departure"  # partenza già passata: non si chiama l'actor
SKIPPED = (BEYOND_HORIZON, PAST_DEPARTURE)
# Campi del raw Apify che sembrano segreti agli scanner (es. GitGuardian) ma non servono
# all'analisi: token di sessione Google Flights opachi. Vengono mascherati prima del salvataggio.
REDACTED_KEYS = frozenset({"bookingToken"})
REDACTED = "REDACTED"

SEARCH_COLS = [
    "search_id",
    "fetched_at_utc",
    "run_id",
    "kind",
    "slot",
    "origin",
    "destination",
    "departure_date",
    "return_date",
    "dtd",
    "cabin",
    "adults",
    "max_stops",
    "status",
    "error",
    "flights_available",
    "price_low",
    "price_high",
    "typical_low",
    "typical_high",
    "source",
    "schema_version",
]
ITIN_COLS = [
    "search_id",
    "rank",
    "itinerary_id",
    "price_total_eur",
    "price_per_pax_eur",
    "airline_code",
    "flight_numbers",
    "operated_by",
    "stops",
    "layovers_min",
    "min_layover_min",
    "layover_airports",
    "duration_min",
    "legroom",
    "is_best",
    "passes_filters",
]
HIST_COLS = ["search_id", "date", "price_eur"]
TP_COLS = [
    "fetched_at_utc",
    "origin",
    "destination",
    "departure_date",
    "return_date",
    "price_eur",
    "airline",
    "transfers",
    "found_at",
    "endpoint",
    "status",
    "error",
    "schema_version",
]


def redact(obj):
    """Copia di `obj` con i valori delle chiavi in REDACTED_KEYS sostituiti da REDACTED."""
    if isinstance(obj, dict):
        return {k: (REDACTED if k in REDACTED_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def search_id(collected_on: date, spec: SearchSpec) -> str:
    """Hash deterministico di (data UTC di raccolta, parametri): rieseguire non duplica."""
    key = "|".join(
        [
            collected_on.isoformat(),
            SOURCE,
            spec.origin,
            spec.destination,
            spec.departure.isoformat(),
            spec.return_date.isoformat(),
            spec.cabin,
            str(spec.adults),
            spec.max_stops,
        ]
    )
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append(path: Path, cols: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerows({c: ("" if r.get(c) is None else r[c]) for c in cols} for r in rows)


@dataclass
class Store:
    root: Path

    def _part(self, sub: str, collected_on: date) -> Path:
        return self.root / "data" / sub / f"{collected_on:%Y-%m}.csv"

    def is_done(self, sid: str, collected_on: date) -> bool:
        """Terminale = esiste una riga ok/empty, oppure un errore non ritentabile."""
        for r in _read_rows(self._part("apify/searches", collected_on)):
            if r["search_id"] == sid and (r["status"] in ("ok", "empty") or r["error"] in SKIPPED):
                return True
        return False

    def write_search(
        self,
        spec: SearchSpec,
        parsed: ParsedSearch,
        *,
        fetched_at: datetime,
        run_id: str,
        raw_items: list[dict] | None = None,
        max_stops: str = "any",
    ) -> bool:
        """Scrive 1 riga searches (+ itinerari, price_history, raw). False se già presente."""
        collected_on = fetched_at.astimezone(UTC).date()
        sid = search_id(collected_on, spec)
        if self.is_done(sid, collected_on):
            return False
        _append(
            self._part("apify/searches", collected_on),
            SEARCH_COLS,
            [
                {
                    "search_id": sid,
                    "fetched_at_utc": iso(fetched_at),
                    "run_id": run_id,
                    "kind": spec.kind,
                    "slot": spec.slot,
                    "origin": spec.origin,
                    "destination": spec.destination,
                    "departure_date": spec.departure.isoformat(),
                    "return_date": spec.return_date.isoformat(),
                    "dtd": (spec.departure - collected_on).days,
                    "cabin": spec.cabin,
                    "adults": spec.adults,
                    "max_stops": max_stops,
                    "status": parsed.status,
                    "error": parsed.error,
                    "flights_available": parsed.flights_available,
                    "price_low": parsed.price_low,
                    "price_high": parsed.price_high,
                    "typical_low": parsed.typical_low,
                    "typical_high": parsed.typical_high,
                    "source": SOURCE,
                    "schema_version": SCHEMA_VERSION,
                }
            ],
        )
        _append(
            self._part("apify/itineraries", collected_on),
            ITIN_COLS,
            [
                {
                    "search_id": sid,
                    **{
                        k: (str(v).lower() if isinstance(v, bool) else v)
                        for k, v in vars(it).items()
                    },
                }
                for it in parsed.itineraries
            ],
        )
        _append(
            self._part("apify/price_history", collected_on),
            HIST_COLS,
            [{"search_id": sid, "date": d, "price_eur": p} for d, p in parsed.price_history],
        )
        if raw_items is not None and spec.kind == "panel":
            p = self.root / "raw" / "apify" / f"{collected_on:%Y-%m-%d}" / f"{sid}.json.gz"
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(p, "wt", encoding="utf-8") as f:
                    json.dump(redact(raw_items), f, ensure_ascii=False)
        return True

    def write_travelpayouts(self, rows: list[dict], fetched_at: datetime) -> int:
        """Append idempotente: chiave = (giorno, origine, dest, partenza, ritorno, compagnia)."""
        collected_on = fetched_at.astimezone(UTC).date()
        path = self._part("travelpayouts", collected_on)
        day = f"{collected_on:%Y-%m-%d}"
        seen = {
            (
                r["origin"],
                r["destination"],
                r["departure_date"],
                r["return_date"],
                r["airline"],
                r["status"],
            )
            for r in _read_rows(path)
            if r["fetched_at_utc"].startswith(day)
        }
        out = []
        for r in rows:
            key = (
                r["origin"],
                r["destination"],
                r.get("departure_date", ""),
                r.get("return_date", ""),
                r.get("airline", ""),
                r["status"],
            )
            if key not in seen:
                seen.add(key)
                out.append(
                    {**r, "fetched_at_utc": iso(fetched_at), "schema_version": SCHEMA_VERSION}
                )
        _append(path, TP_COLS, out)
        return len(out)
