"""Job giornaliero Travelpayouts (SPEC §4.3): mesi × origini → ICN, 6 chiamate.

Idempotente: una query (giorno UTC, origine, destinazione, mese) già presente non viene rifatta.
Gli errori diventano righe status=error. Exit code 1 se qualche query è fallita
(le righe vengono comunque scritte; il workflow le committa lo stesso).
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from amon_sul import store
from amon_sul.config import Config, load_config
from amon_sul.sources import travelpayouts as tp

Fetcher = Callable[..., list[tp.Offer]]


def _row(now: str, month: str, origin: str, dest: str, **kw) -> dict:
    base = {
        "fetched_at_utc": now,
        "query_month": month,
        "origin": origin,
        "destination": dest,
        "departure_date": "",
        "return_date": "",
        "price_eur": "",
        "airline": "",
        "transfers": "",
        "found_at": "",
        "endpoint": tp.ENDPOINT_NAME,
        "status": "ok",
        "error": "",
        "schema_version": store.TRAVELPAYOUTS_SCHEMA_VERSION,
    }
    base.update(kw)
    return base


def run(
    cfg: Config,
    data_dir: Path,
    *,
    now: datetime | None = None,
    fetch: Fetcher = tp.fetch_month,
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    now_s = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    day = now_s[:10]
    path = store.partition_path(data_dir, "travelpayouts", now_s)
    done = {
        (r["origin"], r["destination"], r["query_month"])
        for r in store.read_rows(path)
        if r["fetched_at_utc"][:10] == day and r["status"] != "error"
    }
    t = cfg.travelpayouts
    counts = {"ok": 0, "empty": 0, "error": 0, "skipped": 0}
    for origin in t.origins:
        for month in t.months:
            key = (origin, t.destination, month)
            if key in done:
                counts["skipped"] += 1
                continue
            try:
                offers = fetch(
                    origin,
                    t.destination,
                    month,
                    currency=cfg.currency,
                    market=cfg.market,
                    limit=t.limit,
                )
            except Exception as exc:  # noqa: BLE001  errore = dato
                rows = [_row(now_s, month, origin, t.destination, status="error", error=str(exc))]
                counts["error"] += 1
            else:
                if len(offers) >= t.limit:
                    print(
                        f"WARNING: {origin}-{t.destination} {month}: {len(offers)} offerte = limit, "
                        "possibile troncamento",
                        file=sys.stderr,
                    )
                if offers:
                    rows = [
                        _row(
                            now_s,
                            month,
                            origin,
                            t.destination,
                            departure_date=o.departure_date,
                            return_date=o.return_date,
                            price_eur=o.price_eur,
                            airline=o.airline,
                            transfers="" if o.transfers is None else o.transfers,
                            found_at=o.found_at,
                        )
                        for o in offers
                    ]
                    counts["ok"] += 1
                else:
                    rows = [_row(now_s, month, origin, t.destination, status="empty")]
                    counts["empty"] += 1
            store.append_rows(path, store.TRAVELPAYOUTS_COLUMNS, rows)
    return counts


def main() -> int:
    counts = run(load_config(), Path("data"))
    print(f"travelpayouts: {counts}")
    return 1 if counts["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
