"""Costruisce _site/ per GitHub Pages: site/index.html + data.json aggregato dai CSV.

Solo lettura di data/; nessuna scrittura fuori da --out. Python puro (stdlib).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from amon_sul.config import DEFAULT_CONFIG, load_config
from amon_sul.store import iso, utc_now

CABIN_LABEL = {"economy": "eco", "premium_economy": "PE"}


def _all(root: Path, sub: str) -> list[dict]:
    rows: list[dict] = []
    for p in sorted((root / "data" / sub).glob("*.csv")):
        with p.open(newline="", encoding="utf-8") as f:
            rows.extend(csv.DictReader(f))
    return rows


def _best_per_pax(root: Path) -> dict[str, float]:
    """search_id -> prezzo/persona minimo tra gli itinerari con passes_filters=true."""
    best: dict[str, float] = {}
    for it in _all(root, "apify/itineraries"):
        if it["passes_filters"] == "true":
            p = float(it["price_per_pax_eur"])
            best[it["search_id"]] = min(p, best.get(it["search_id"], p))
    return best


def build_data(root: Path) -> dict:
    best = _best_per_pax(root)
    searches = [s for s in _all(root, "apify/searches") if s["status"] == "ok"]
    series: dict[tuple, dict] = {}
    heat: dict[str, dict[tuple, float]] = defaultdict(dict)
    for s in searches:
        sid = s["search_id"]
        if sid not in best:
            continue
        collected = s["fetched_at_utc"][:10]
        if s["kind"] == "panel":
            key = (s["slot"], s["origin"], s["cabin"], s["adults"])
            e = series.setdefault(
                key,
                {
                    "slot": s["slot"],
                    "origin": s["origin"],
                    "cabin": s["cabin"],
                    "adults": int(s["adults"]),
                    "departure": s["departure_date"],
                    "return": s["return_date"],
                    "points": {},
                },
            )
            e["points"][collected] = {
                "collected": collected,
                "dtd": int(s["dtd"]),
                "price": best[sid],
            }
        elif s["kind"] == "sweep":
            cell = (s["departure_date"], collected)
            old = heat[s["origin"]].get(cell)
            heat[s["origin"]][cell] = best[sid] if old is None else min(old, best[sid])
    panel = []
    for e in sorted(
        series.values(), key=lambda x: (x["slot"], x["origin"], x["cabin"], -x["adults"])
    ):
        e["label"] = f"{e['origin']} {CABIN_LABEL[e['cabin']]} {e['adults']}pax"
        e["points"] = sorted(e["points"].values(), key=lambda p: p["collected"])
        panel.append(e)
    sweep = {}
    for origin, cells in sorted(heat.items()):
        deps = sorted({c[0] for c in cells})
        cols = sorted({c[1] for c in cells})
        sweep[origin] = {
            "departures": deps,
            "collected": cols,
            "cells": [[cells.get((d, c)) for c in cols] for d in deps],
        }
    tp: dict[tuple, dict] = {}
    for r in _all(root, "travelpayouts"):
        if r["status"] != "ok" or not r["price_eur"]:
            continue
        key = (r["origin"], r["departure_date"], r["return_date"])
        day = r["fetched_at_utc"][:10]
        pts = tp.setdefault(key, {})
        pts[day] = min(float(r["price_eur"]), pts.get(day, float("inf")))
    cfg = load_config(root / "config.yaml" if (root / "config.yaml").exists() else DEFAULT_CONFIG)
    slots = [
        {
            "slot": k,
            "departure": d.isoformat(),
            "return": (d + timedelta(days=cfg.stay_days)).isoformat(),
            "available_from": (d + timedelta(days=cfg.stay_days - cfg.horizon_days)).isoformat(),
        }
        for k, d in cfg.panel_slots.items()
    ]
    return {
        "generated_at": iso(utc_now()),
        "slots": slots,
        "origins": cfg.sweep_origins,
        "n_searches_ok": len(searches),
        "panel": panel,
        "sweep": sweep,
        "travelpayouts": [
            {
                "origin": k[0],
                "departure": k[1],
                "return": k[2],
                "points": [{"collected": d, "price": p} for d, p in sorted(v.items())],
            }
            for k, v in sorted(tp.items())
        ],
    }


def build(root: Path, out: Path) -> dict:
    data = build_data(root)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(root / "site", out, dirs_exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if (root / "data").exists():
        shutil.copytree(root / "data", out / "data")
    (out / ".nojekyll").write_text("")
    return data


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    args = ap.parse_args()
    d = build(Path.cwd(), Path(args.out))
    print(f"site: {d['n_searches_ok']} ricerche ok, {len(d['panel'])} serie pannello")


if __name__ == "__main__":
    main()
