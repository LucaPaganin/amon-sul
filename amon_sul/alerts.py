"""Alert deterministici (SPEC §6) + invio Telegram. Senza secret: solo warning, mai errore."""

from __future__ import annotations

import csv
import logging
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from amon_sul.config import load_config
from amon_sul.sources.apify import itinerary_passes
from amon_sul.store import SEARCH_COLS, iso

log = logging.getLogger("amon_sul.alerts")
ALERT_LOG_COLS = ["sent_at_utc", "type", "key", "price_eur"]


@dataclass(frozen=True)
class Alert:
    type: str  # new_min | run_failed
    key: str
    text: str
    price_eur: float | None = None


def send_telegram(text: str, client: httpx.Client | None = None) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        log.warning("Secret Telegram mancanti: alert non inviato (%s)", text.splitlines()[0])
        return False
    try:
        r = (client or httpx).post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text},
            timeout=20,
        )
        r.raise_for_status()
        return True
    except Exception as e:  # noqa: BLE001 - un alert fallito non deve far fallire il job
        log.warning("Invio Telegram fallito: %s", type(e).__name__)
        return False


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _all(root: Path, sub: str) -> list[dict]:
    out: list[dict] = []
    for p in sorted((root / "data" / sub).glob("*.csv")):
        out.extend(_rows(p))
    return out


def find_new_minima(root: Path, run_start: datetime) -> list[Alert]:
    """Nuovo minimo per (origine, partenza, ritorno, cabina, pax), filtri applicati in lettura.

    Serve almeno una osservazione precedente: la prima non genera alert.
    """
    cutoff = iso(run_start)
    searches = {r["search_id"]: r for r in _all(root, "apify/searches") if r["status"] == "ok"}
    cfg = load_config()
    best: dict[str, float] = {}
    for it in _all(root, "apify/itineraries"):
        if (
            it["search_id"] in searches
            and it["price_total_eur"]  # Google elenca anche voli senza prezzo
            and itinerary_passes(it, searches[it["search_id"]]["origin"], cfg)
        ):
            p = float(it["price_total_eur"])
            best[it["search_id"]] = min(p, best.get(it["search_id"], p))
    prev: dict[tuple, float] = {}
    cur: dict[tuple, float] = defaultdict(lambda: float("inf"))
    for sid, price in best.items():
        s = searches[sid]
        key = (
            s["origin"],
            s["destination"],
            s["departure_date"],
            s["return_date"],
            s["cabin"],
            s["adults"],
        )
        if s["fetched_at_utc"] >= cutoff:
            cur[key] = min(cur[key], price)
        else:
            prev[key] = min(prev.get(key, price), price)
    alerts = []
    for key, price in sorted(cur.items()):
        if key in prev and price < prev[key]:
            k = "|".join(key)
            alerts.append(
                Alert(
                    "new_min",
                    k,
                    f"Nuovo minimo {key[0]}->{key[1]} {key[2]}/{key[3]} {key[4]} "
                    f"{key[5]} pax: {price:.0f} EUR (prima {prev[key]:.0f})",
                    price,
                )
            )
    return alerts


def failure_alert(job: str, attempted: int, ok: int, errors: int, run_id: str) -> Alert | None:
    if attempted and (ok == 0 or errors):
        return Alert(
            "run_failed",
            job,
            f"Raccolta {job} problematica (run {run_id}): "
            f"{ok}/{attempted} ricerche ok, {errors} errori",
        )
    return None


def dispatch(root: Path, alerts: list[Alert], now: datetime, cooldown_hours: int) -> int:
    """Invia gli alert fuori cooldown e li registra in data/alerts/log.csv (append-only)."""
    log_path = root / "data" / "alerts" / "log.csv"
    history = _rows(log_path)
    limit = iso(now - timedelta(hours=cooldown_hours))
    sent = 0
    for a in alerts:
        if any(
            h["type"] == a.type and h["key"] == a.key and h["sent_at_utc"] >= limit for h in history
        ):
            continue
        if send_telegram(a.text):
            log_path.parent.mkdir(parents=True, exist_ok=True)
            new = not log_path.exists()
            with log_path.open("a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=ALERT_LOG_COLS, lineterminator="\n")
                if new:
                    w.writeheader()
                w.writerow(
                    {
                        "sent_at_utc": iso(now),
                        "type": a.type,
                        "key": a.key,
                        "price_eur": "" if a.price_eur is None else a.price_eur,
                    }
                )
            sent += 1
    return sent


__all__ = ["Alert", "dispatch", "failure_alert", "find_new_minima", "send_telegram", "SEARCH_COLS"]
