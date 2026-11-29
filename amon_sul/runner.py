"""Esecuzione di un insieme di ricerche: skip idempotente, errori come dati, alert."""

from __future__ import annotations

import logging
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from amon_sul import alerts
from amon_sul.config import Config, SearchSpec, load_config
from amon_sul.sources.apify import FlightSource, ParsedSearch, parse_items
from amon_sul.store import BEYOND_HORIZON, PAST_DEPARTURE, Store, search_id, utc_now

log = logging.getLogger("amon_sul")


@dataclass
class Summary:
    attempted: int = 0  # ricerche effettivamente inviate all'actor
    ok: int = 0
    empty: int = 0
    errors: int = 0  # errori veri (esclusi beyond_horizon)
    beyond_horizon: int = 0
    past_departure: int = 0  # partenza già passata (saltata, come beyond_horizon)
    skipped: int = 0  # già presenti oggi (idempotenza)


def run_searches(
    specs: list[SearchSpec],
    cfg: Config,
    store: Store,
    source: FlightSource,
    *,
    now: datetime | None = None,
    run_id: str | None = None,
) -> Summary:
    now = now or utc_now()
    run_id = run_id or uuid.uuid4().hex[:12]
    today, s = now.date(), Summary()
    for spec in specs:
        if store.is_done(search_id(today, spec), today):
            s.skipped += 1
            continue
        if spec.departure < today:
            store.write_search(
                spec, ParsedSearch("error", PAST_DEPARTURE), fetched_at=now, run_id=run_id
            )
            s.past_departure += 1
            continue
        if cfg.beyond_horizon(spec, today):
            store.write_search(
                spec, ParsedSearch("error", BEYOND_HORIZON), fetched_at=now, run_id=run_id
            )
            s.beyond_horizon += 1
            continue
        s.attempted += 1
        items, err = source.search(spec)
        parsed = ParsedSearch("error", err) if err else parse_items(items, spec, cfg)
        store.write_search(spec, parsed, fetched_at=now, run_id=run_id, raw_items=items or None)
        if parsed.status == "ok":
            s.ok += 1
        elif parsed.status == "empty":
            s.empty += 1
        else:
            s.errors += 1
            log.error("ricerca fallita %s %s: %s", spec.origin, spec.departure, parsed.error)
    return s


def main(job: str, specs_fn, root: Path | None = None, source: FlightSource | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config()
    store = Store(root or Path.cwd())
    start = utc_now()
    if source is None:
        from amon_sul.sources.apify import ApifySource

        try:
            source = ApifySource(cfg)
        except RuntimeError as e:  # token mancante: errori come dati, mai buchi
            log.error("%s", e)
            specs = specs_fn(cfg)
            summary = Summary()
            for spec in specs:
                if not store.is_done(search_id(start.date(), spec), start.date()):
                    err = ParsedSearch("error", str(e))
                    summary.errors += 1
                    store.write_search(spec, err, fetched_at=start, run_id="no-token")
            alerts.dispatch(
                root or Path.cwd(),
                [
                    a
                    for a in [
                        alerts.failure_alert(job, summary.errors, 0, summary.errors, "no-token")
                    ]
                    if a
                ],
                start,
                cfg.cooldown_hours,
            )
            return 1
    summary = run_searches(specs_fn(cfg), cfg, store, source, now=start)
    log.info("%s: %s", job, summary)
    found = alerts.find_new_minima(store.root, start)
    fail = alerts.failure_alert(
        job,
        summary.attempted,
        summary.ok + summary.empty,
        summary.errors,
        start.strftime("%Y%m%dT%H%M%SZ"),
    )
    alerts.dispatch(store.root, found + ([fail] if fail else []), start, cfg.cooldown_hours)
    return 1 if fail else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit("usa: python -m amon_sul.jobs.panel | sweep | travelpayouts")
