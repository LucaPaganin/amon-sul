"""Costruisce _site/ per GitHub Pages: site/index.html + data.json aggregato dai CSV.

Solo lettura di data/; nessuna scrittura fuori da --out. Python puro (stdlib).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from amon_sul.config import load_config
from amon_sul.sources.apify import itinerary_passes
from amon_sul.store import SKIPPED, iso, utc_now

CABIN_LABEL = {"economy": "eco", "premium_economy": "PE"}


def _all(root: Path, sub: str) -> list[dict]:
    rows: list[dict] = []
    for p in sorted((root / "data" / sub).glob("*.csv")):
        with p.open(newline="", encoding="utf-8") as f:
            rows.extend(csv.DictReader(f))
    return rows


def _valid_itineraries(root: Path) -> list[dict]:
    """Itinerari con prezzo che passano i filtri correnti (config.yaml), valutati in lettura.

    Google elenca anche voli senza prezzo: restano nei CSV ma non entrano nei calcoli.
    """
    cfg = load_config()
    origin = {s["search_id"]: s["origin"] for s in _all(root, "apify/searches")}
    return [
        it
        for it in _all(root, "apify/itineraries")
        if it["search_id"] in origin
        and it["price_per_pax_eur"]
        and itinerary_passes(it, origin[it["search_id"]], cfg)
    ]


def _best_per_pax(root: Path) -> dict[str, float]:
    """search_id -> prezzo/persona minimo tra gli itinerari che passano i filtri correnti."""
    best: dict[str, float] = {}
    for it in _valid_itineraries(root):
        p = float(it["price_per_pax_eur"])
        best[it["search_id"]] = min(p, best.get(it["search_id"], p))
    return best


def _best_itinerary(root: Path) -> dict[str, dict]:
    """search_id -> dettagli (scali, durata) dell'itinerario più economico che passa i filtri."""
    out: dict[str, tuple[float, dict]] = {}
    for it in _valid_itineraries(root):
        p = float(it["price_per_pax_eur"])
        if it["search_id"] in out and out[it["search_id"]][0] <= p:
            continue
        mins = [int(m) for m in it["layovers_min"].split("|") if m]
        out[it["search_id"]] = (
            p,
            {
                "flights": [f for f in it["flight_numbers"].split("|") if f],
                "stops": int(it["stops"]),
                "layovers_min": mins,
                "layover_airports": [a for a in it["layover_airports"].split("|") if a],
                "duration_min": int(it["duration_min"]) if it["duration_min"] else None,
            },
        )
    return {k: v[1] for k, v in out.items()}


def _overview(panel: list[dict], details: dict[tuple, dict] | None = None) -> list[dict]:
    """Per (origine, cabina): serie con il prezzo attuale più basso (a persona)."""
    best: dict[tuple, dict] = {}
    # solo serie aggiornate all'ultima raccolta: una serie ferma non è "il prezzo di oggi"
    latest = max((s["points"][-1]["collected"] for s in panel if s["points"]), default="")
    for s in panel:
        if not s["points"] or s["points"][-1]["collected"] != latest:
            continue
        last, first = s["points"][-1], s["points"][0]
        cur = {
            "origin": s["origin"],
            "destination": s["destination"],
            "cabin": s["cabin"],
            "slot": s["slot"],
            "departure": s["departure"],
            "return": s["return"],
            "current": last["price"],
            "first": first["price"],
            "min": min(p["price"] for p in s["points"]),
            "last_collected": last["collected"],
            "n_points": len(s["points"]),
            "itinerary": (details or {}).get(
                (s["slot"], s["origin"], s["destination"], s["cabin"], str(s["adults"]))
            ),
        }
        k = (s["origin"], s["destination"], s["cabin"])
        if k not in best or cur["current"] < best[k]["current"]:
            best[k] = cur
    return [best[k] for k in sorted(best)]


def _status(root: Path) -> dict:
    """Stato raccolta: ricerche ok/errore per giorno e tipo, ultimi errori, alert inviati."""
    days: dict[tuple, dict] = {}
    errors: list[dict] = []
    for s in _all(root, "apify/searches"):
        day = s["fetched_at_utc"][:10]
        d = days.setdefault(
            (day, s["kind"]),
            {"date": day, "kind": s["kind"], "ok": 0, "empty": 0, "horizon": 0, "error": 0},
        )
        if s["status"] == "ok":
            d["ok"] += 1
        elif s["status"] == "empty":
            d["empty"] += 1
        elif s["error"] in SKIPPED:  # atteso: data oltre il limite di vendita di Google
            d["horizon"] += 1
        else:
            d["error"] += 1
            errors.append(
                {
                    "at": s["fetched_at_utc"],
                    "kind": s["kind"],
                    "origin": s["origin"],
                    "departure": s["departure_date"],
                    "error": s["error"][:140],
                }
            )
    tp_days: dict[str, dict] = {}
    dest = load_config().destination
    for r in _all(root, "travelpayouts"):
        if r["destination"] != dest:  # rotta sentinella: non entra nei conteggi
            continue
        day = r["fetched_at_utc"][:10]
        d = tp_days.setdefault(day, {"date": day, "ok": 0, "empty": 0, "error": 0})
        d[r["status"] if r["status"] in ("ok", "empty") else "error"] += 1
    alerts = []
    log = root / "data" / "alerts" / "log.csv"
    if log.exists():
        with log.open(newline="", encoding="utf-8") as f:
            alerts = list(csv.DictReader(f))
    return {
        "google_days": sorted(days.values(), key=lambda d: (d["date"], d["kind"]), reverse=True)[
            :14
        ],
        "travelpayouts_days": sorted(tp_days.values(), key=lambda d: d["date"], reverse=True)[:14],
        "errors": sorted(errors, key=lambda e: e["at"], reverse=True)[:10],
        "alerts": sorted(alerts, key=lambda a: a["sent_at_utc"], reverse=True)[:15],
    }


def _summary(root: Path) -> dict:
    """Riepilogo per la Panoramica: ricerche fatte e stato di ogni combinazione di date (P1..)."""
    cfg = load_config()
    rows = _all(root, "apify/searches")
    # una riga per search_id (i retry ripetono lo stesso id): vale lo stato migliore
    rank = {"ok": 0, "empty": 1, "horizon": 2, "error": 3}
    best: dict[str, str] = {}
    for r in rows:
        if r["status"] in ("ok", "empty"):
            st = r["status"]
        elif r["error"] in SKIPPED:
            st = "horizon"
        else:
            st = "error"
        if r["search_id"] not in best or rank[st] < rank[best[r["search_id"]]]:
            best[r["search_id"]] = st
    c = {"planned": len(best), "ok": 0, "empty": 0, "horizon": 0, "error": 0}
    for st in best.values():
        c[st] += 1
    # le oltre-orizzonte sono registrate senza chiamare Google (runner.py)
    c["launched"] = c["planned"] - c["horizon"]
    n_variants = sum(len(v) for v in cfg.panel_variants.values())
    slots = []
    for slot, dep in cfg.panel_slots.items():
        ret = dep + timedelta(days=cfg.stay_days)
        got = sorted(
            r["fetched_at_utc"][:10]
            for r in rows
            if r["kind"] == "panel" and r["slot"] == slot and r["status"] == "ok"
        )
        slots.append(
            {
                "slot": slot,
                "departure": dep.isoformat(),
                "return": ret.isoformat(),
                "variants": n_variants,
                "active": bool(got),
                "first_ok": got[0] if got else None,
                # Google vende il ritorno fino a oggi + horizon_days
                "available_from": (ret - timedelta(days=cfg.horizon_days)).isoformat(),
            }
        )
    sweep = cfg.sweep_specs()
    return {
        "searches": c,
        "collection_days": len({r["fetched_at_utc"][:10] for r in rows}),
        "horizon_days": cfg.horizon_days,
        "panel_variants": n_variants,
        "slots": slots,
        "sweep": {
            "dates": len({sp.departure for sp in sweep}),
            "origins": list(cfg.sweep_origins),
            "step_days": cfg.sweep_step,
        },
    }


def build_data(root: Path) -> dict:
    best = _best_per_pax(root)
    searches = [s for s in _all(root, "apify/searches") if s["status"] == "ok"]
    series: dict[tuple, dict] = {}
    itin = _best_itinerary(root)
    detail: dict[tuple, dict] = {}  # ultima rilevazione di ogni serie -> itinerario migliore
    heat: dict[str, dict[tuple, float]] = defaultdict(dict)
    for s in searches:
        sid = s["search_id"]
        if sid not in best:
            continue
        collected = s["fetched_at_utc"][:10]
        if s["kind"] == "panel":
            key = (s["slot"], s["origin"], s["destination"], s["cabin"], s["adults"])
            e = series.setdefault(
                key,
                {
                    "slot": s["slot"],
                    "origin": s["origin"],
                    "destination": s["destination"],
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
            if sid in itin:
                e["points"][collected]["itinerary"] = itin[sid]
                detail[key] = itin[sid]
        elif s["kind"] == "sweep":
            cell = (s["departure_date"], collected)
            old = heat[s["origin"]].get(cell)
            heat[s["origin"]][cell] = best[sid] if old is None else min(old, best[sid])
    panel = []
    dest0 = load_config().destination
    for e in sorted(
        series.values(),
        key=lambda x: (x["slot"], x["origin"], x["destination"], x["cabin"], -x["adults"]),
    ):
        route = e["origin"] if e["destination"] == dest0 else f"{e['origin']}→{e['destination']}"
        e["label"] = f"{route} {CABIN_LABEL[e['cabin']]} {e['adults']}pax"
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
    dest = load_config().destination  # le rotte extra (sentinella) non vanno in dashboard
    tp: dict[tuple, dict] = {}
    control: dict[tuple, dict] = {}  # rotte di controllo: solo tabella, fuori dai grafici
    for r in _all(root, "travelpayouts"):
        if r["status"] != "ok" or not r["price_eur"]:
            continue
        day, price = r["fetched_at_utc"][:10], float(r["price_eur"])
        if r["destination"] != dest:
            key = (r["origin"], r["destination"], r["departure_date"], r["return_date"])
            c = control.setdefault(
                key, {"price": price, "day": day, "airline": "", "transfers": ""}
            )
            if (day, -price) >= (
                c["day"],
                -c["price"],
            ):  # ultima rilevazione, a parità la più bassa
                c.update(price=price, day=day, airline=r["airline"], transfers=r["transfers"])
            continue
        key = (r["origin"], r["departure_date"], r["return_date"])
        pts = tp.setdefault(key, {})
        pts[day] = min(price, pts.get(day, float("inf")))
    return {
        "generated_at": iso(utc_now()),
        "n_searches_ok": len(searches),
        "overview": _overview(panel, detail),
        "summary": _summary(root),
        "status": _status(root),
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
        "travelpayouts_control": [
            {
                "origin": k[0],
                "destination": k[1],
                "departure": k[2],
                "return": k[3],
                "price": c["price"],
                "collected": c["day"],
                "airline": c["airline"],
                "transfers": c["transfers"],
            }
            for k, c in sorted(control.items())
        ],
    }


def build(root: Path, out: Path) -> dict:
    data = build_data(root)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(root / "site", out, dirs_exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    # cache-busting: ?v=<hash del contenuto>, cambia solo quando il file cambia davvero
    ver = {
        a: hashlib.sha256((out / a).read_bytes()).hexdigest()[:10]
        for a in ("app.js", "style.css", "chart.umd.js")
        if (out / a).exists()
    }
    for page in out.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        for asset, h in ver.items():
            html = html.replace(f'"{asset}"', f'"{asset}?v={h}"')
        page.write_text(html, encoding="utf-8")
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
