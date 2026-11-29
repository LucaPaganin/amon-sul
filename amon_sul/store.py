"""Scrittura CSV append-only partizionati per mese. Mai modificare righe esistenti."""

from __future__ import annotations

import csv
from pathlib import Path

TRAVELPAYOUTS_SCHEMA_VERSION = 1
TRAVELPAYOUTS_COLUMNS = [
    "fetched_at_utc",
    "query_month",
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


def partition_path(data_dir: Path, source: str, fetched_at_utc: str) -> Path:
    return Path(data_dir) / source / f"{fetched_at_utc[:7]}.csv"


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def append_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        if new_file:
            writer.writeheader()
        writer.writerows(rows)
