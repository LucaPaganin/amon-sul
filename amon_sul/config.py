"""Caricamento e validazione di config.yaml (unica fonte di verità, SPEC §2/§4)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml

CABINS = {"economy", "premium_economy"}
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SearchSpec:
    """Parametri deterministici di una ricerca (ritorno = partenza + stay_days)."""

    kind: str  # panel | sweep | adhoc
    slot: str  # P1..P3 per il pannello, "" per lo sweep
    origin: str
    destination: str
    departure: date
    return_date: date
    cabin: str
    adults: int
    max_stops: str = "any"


@dataclass(frozen=True)
class TpRoute:
    """Una rotta Travelpayouts con i mesi di partenza da interrogare."""

    origin: str
    destination: str
    months: tuple[str, ...]


def _tp_routes(raw: dict, default_months: list[str]) -> list[TpRoute]:
    routes = []
    for r in raw["routes"]:
        months = tuple(r.get("months") or default_months)
        route = TpRoute(str(r["origin"]), str(r["destination"]), months)
        for code in (route.origin, route.destination):
            if not re.fullmatch(r"[A-Z]{3}", code):
                raise ConfigError(f"travelpayouts: codice IATA non valido: {code!r}")
        if len(set(months)) != len(months):
            raise ConfigError(
                f"travelpayouts: mesi duplicati nella rotta {route.origin}-{route.destination}"
            )
        for m in months:
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(m)):
                raise ConfigError(f"travelpayouts: mese non valido (YYYY-MM): {m!r}")
        routes.append(route)
    if not routes:
        raise ConfigError("travelpayouts: nessuna rotta configurata")
    return routes


@dataclass(frozen=True)
class Config:
    schema_version: int
    destination: str
    stay_days: int
    horizon_days: int
    top_n: int
    market: str
    currency: str
    language: str
    min_layover: dict[str, int]
    max_layover: dict[str, int]  # solo origini con tetto attivo (max_layover_min non null)
    panel_slots: dict[str, date]
    panel_variants: dict[str, list[dict]]
    sweep_start: date
    sweep_end: date
    sweep_step: int
    sweep_origins: list[str]
    sweep_cabin: str
    sweep_adults: int
    tp_routes: list[TpRoute]
    cooldown_hours: int

    def panel_specs(self) -> list[SearchSpec]:
        specs = []
        for slot, dep in self.panel_slots.items():
            for route, variants in self.panel_variants.items():
                origin, destination = split_route(route, self.destination)
                for v in variants:
                    specs.append(
                        self._spec("panel", slot, origin, dep, v["cabin"], v["adults"], destination)
                    )
        return specs

    def sweep_specs(self) -> list[SearchSpec]:
        specs, d = [], self.sweep_start
        while d <= self.sweep_end:
            for origin in self.sweep_origins:
                specs.append(
                    self._spec("sweep", "", origin, d, self.sweep_cabin, self.sweep_adults)
                )
            d += timedelta(days=self.sweep_step)
        return specs

    def _spec(self, kind, slot, origin, dep, cabin, adults, destination=None) -> SearchSpec:
        return SearchSpec(
            kind,
            slot,
            origin,
            destination or self.destination,
            dep,
            dep + timedelta(days=self.stay_days),
            cabin,
            adults,
        )

    def beyond_horizon(self, spec: SearchSpec, collected_on: date) -> bool:
        """True se Google Flights non vende ancora la data di ritorno (SPEC §4.5)."""
        return spec.return_date > collected_on + timedelta(days=self.horizon_days)


def split_route(route: str, default_destination: str) -> tuple[str, str]:
    """Chiave di `panel.variants`: "MXP" (destinazione di default) oppure "MXP-PVG"."""
    origin, _, destination = route.partition("-")
    destination = destination or default_destination
    for code in (origin, destination):
        if not re.fullmatch(r"[A-Z]{3}", code):
            raise ConfigError(f"panel.variants: rotta non valida {route!r}")
    return origin, destination


def _d(value, name: str) -> date:
    try:
        return value if isinstance(value, date) else date.fromisoformat(str(value))
    except ValueError as e:
        raise ConfigError(f"{name}: data non valida {value!r}") from e


def load_config(path: Path | str = DEFAULT_CONFIG) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    try:
        variants = raw["panel"]["variants"]
        for origin, vs in variants.items():
            split_route(origin, raw["destination"])
            for v in vs:
                if v["cabin"] not in CABINS:
                    raise ConfigError(f"{origin}: cabina non valida {v['cabin']!r}")
                if not 1 <= int(v["adults"]) <= 9:
                    raise ConfigError(f"{origin}: adults fuori range {v['adults']!r}")
        sw = raw["sweep"]
        cfg = Config(
            schema_version=int(raw["schema_version"]),
            destination=raw["destination"],
            stay_days=int(raw["stay_days"]),
            horizon_days=int(raw["horizon_days"]),
            top_n=int(raw["top_n"]),
            market=raw["market"],
            currency=raw["currency"],
            language=raw["language"],
            min_layover={k: int(v["min_layover_min"]) for k, v in raw["filters"].items()},
            max_layover={
                k: int(v["max_layover_min"])
                for k, v in raw["filters"].items()
                if v.get("max_layover_min") is not None
            },
            panel_slots={k: _d(v, f"panel.slots.{k}") for k, v in raw["panel"]["slots"].items()},
            panel_variants=variants,
            sweep_start=_d(sw["start"], "sweep.start"),
            sweep_end=_d(sw["end"], "sweep.end"),
            sweep_step=int(sw["step_days"]),
            sweep_origins=list(sw["origins"]),
            sweep_cabin=sw["cabin"],
            sweep_adults=int(sw["adults"]),
            tp_routes=_tp_routes(raw["travelpayouts"], list(raw["travelpayouts"]["months"])),
            cooldown_hours=int(raw["alerts"]["cooldown_hours"]),
        )
    except KeyError as e:
        raise ConfigError(f"chiave mancante in config: {e}") from e
    if cfg.sweep_cabin not in CABINS or cfg.sweep_step < 1 or cfg.sweep_start > cfg.sweep_end:
        raise ConfigError("sezione sweep non valida")
    if cfg.currency != "EUR":
        raise ConfigError("la valuta deve essere EUR (SPEC §2)")
    return cfg
