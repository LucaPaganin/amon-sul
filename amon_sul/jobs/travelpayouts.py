"""Sweep Travelpayouts giornaliero, gratuito (SPEC §4.3): python -m amon_sul.jobs.travelpayouts"""

import logging
import sys
from pathlib import Path

from amon_sul import alerts
from amon_sul.config import load_config
from amon_sul.sources.travelpayouts import TravelpayoutsSource, empty_row, error_row
from amon_sul.store import Store, utc_now

log = logging.getLogger("amon_sul")


def main(root: Path | None = None, source: TravelpayoutsSource | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg, now = load_config(), utc_now()
    store = Store(root or Path.cwd())
    rows: list[dict] = []
    try:
        source = source or TravelpayoutsSource()
        for route in cfg.tp_routes:
            origin, destination = route.origin, route.destination
            for month in route.months:
                found = source.month(origin, destination, month, cfg.stay_days)
                rows += found or [empty_row(origin, destination, month)]
    except RuntimeError as e:
        log.error("%s", e)
        rows = [
            error_row(r.origin, r.destination, m, str(e)) for r in cfg.tp_routes for m in r.months
        ]
    errors = sum(r["status"] == "error" for r in rows)
    written = store.write_travelpayouts(rows, now)
    log.info("travelpayouts: %d righe nuove, %d errori", written, errors)
    fail = alerts.failure_alert(
        "travelpayouts", len(rows), len(rows) - errors, errors, now.strftime("%Y%m%dT%H%M%SZ")
    )
    if fail:
        alerts.dispatch(store.root, [fail], now, cfg.cooldown_hours)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
