"""Carica e valida config.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.yaml"
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_IATA = re.compile(r"^[A-Z]{3}$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class TravelpayoutsConfig:
    origins: tuple[str, ...]
    destination: str
    months: tuple[str, ...]
    limit: int


@dataclass(frozen=True)
class Config:
    currency: str
    market: str
    travelpayouts: TravelpayoutsConfig


def load_config(path: Path | str = DEFAULT_PATH) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    try:
        tp = raw["travelpayouts"]
        cfg = Config(
            currency=str(raw["currency"]).upper(),
            market=str(raw["market"]).lower(),
            travelpayouts=TravelpayoutsConfig(
                origins=tuple(tp["origins"]),
                destination=str(tp["destination"]),
                months=tuple(tp["months"]),
                limit=int(tp["limit"]),
            ),
        )
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"config.yaml non valido: {exc!r}") from exc
    t = cfg.travelpayouts
    for code in (*t.origins, t.destination):
        if not _IATA.match(code):
            raise ConfigError(f"codice IATA non valido: {code!r}")
    for month in t.months:
        if not _MONTH.match(month):
            raise ConfigError(f"mese non valido (atteso YYYY-MM): {month!r}")
    if not 1 <= t.limit <= 1000:
        raise ConfigError("travelpayouts.limit deve essere tra 1 e 1000")
    return cfg
