import json

from amon_sul.runner import run_searches
from amon_sul.site_build import build, build_data
from amon_sul.sources.travelpayouts import parse_response
from amon_sul.store import Store
from tests.conftest import NOW, FakeSource
from tests.tools import fixture_tp


def test_build_data_and_site(cfg, tmp_path):
    store = Store(tmp_path)
    run_searches(cfg.panel_specs(), cfg, store, FakeSource(), now=NOW)
    store.write_travelpayouts(parse_response(fixture_tp(), "MXP", "ICN"), NOW)
    d = build_data(tmp_path)
    assert d["n_searches_ok"] == 9 and len(d["panel"]) == 9  # A0, P0, P1 prenotabili il 2026-11-28
    mxp2 = next(s for s in d["panel"] if s["label"] == "MXP eco 2pax" and s["slot"] == "P1")
    assert mxp2["slot"] == "P1" and mxp2["points"][0]["price"] == 664
    pt = mxp2["points"][0]["itinerary"]  # ogni punto dice con quale itinerario è stato calcolato
    assert pt["flights"] and len(pt["layovers_min"]) == pt["stops"]
    goa = next(s for s in d["panel"] if s["origin"] == "GOA" and s["slot"] == "P1")
    assert goa["points"][0]["price"] >= 798.5  # solo itinerari con layover >= 180 min
    assert d["travelpayouts"][0]["points"][0]["price"] == 742
    ov = next(o for o in d["overview"] if o["origin"] == "MXP")
    assert ov["current"] == ov["min"] == 664 and ov["n_points"] == 1
    it = ov["itinerary"]
    assert it["stops"] == len(it["layovers_min"]) == len(it["layover_airports"]) >= 0
    assert it["duration_min"] > 0
    assert all(m >= 180 for m in it["layovers_min"])  # il minimo vale anche per MXP, in lettura
    assert d["status"]["google_days"][0]["ok"] > 0 and d["status"]["alerts"] == []
    assert d["status"]["travelpayouts_days"][0]["ok"] > 0
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text("<html></html>")
    build(tmp_path, tmp_path / "_site")
    assert json.loads((tmp_path / "_site" / "data.json").read_text())["panel"]
    assert (tmp_path / "_site" / "data" / "apify" / "searches").exists()


def test_empty_data_builds(tmp_path):
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text("x")
    d = build(tmp_path, tmp_path / "o")
    assert d["panel"] == [] and d["overview"] == []
    assert d["status"]["errors"] == []


def test_status_separates_horizon_empty_and_errors(tmp_path):
    from amon_sul.site_build import _status

    d = tmp_path / "data" / "apify" / "searches"
    d.mkdir(parents=True)
    cols = "search_id,fetched_at_utc,kind,origin,departure_date,status,error"
    rows = [
        "a,2026-11-28T10:00:00Z,sweep,MXP,2027-10-13,error,beyond_horizon",
        "b,2026-11-28T10:00:00Z,sweep,GOA,2027-09-22,error,actor_run_failed",
        "c,2026-11-28T10:00:00Z,sweep,MXP,2027-09-22,empty,",
        "d,2026-11-28T10:00:00Z,sweep,MXP,2027-09-25,ok,",
    ]
    (d / "2026-11.csv").write_text("\n".join([cols, *rows]) + "\n")
    st = _status(tmp_path)
    day = st["google_days"][0]
    assert (day["ok"], day["empty"], day["horizon"], day["error"]) == (1, 1, 1, 1)
    assert [e["error"] for e in st["errors"]] == ["actor_run_failed"]


def test_overview_ignores_stale_series():
    from amon_sul.site_build import _overview

    def s(origin, day, price):
        return {
            "origin": origin,
            "destination": "ICN",
            "cabin": "economy",
            "adults": 2,
            "slot": "P1",
            "departure": "x",
            "return": "y",
            "points": [{"collected": day, "price": price}],
        }

    ov = _overview([s("MXP", "2026-11-20", 100), s("MXP", "2026-11-28", 700)])
    assert ov[0]["current"] == 700


def test_summary_counts_and_slots(cfg, tmp_path, monkeypatch):
    from amon_sul.site_build import _summary

    monkeypatch.setattr("amon_sul.site_build.load_config", lambda: cfg)

    d = tmp_path / "data" / "apify" / "searches"
    d.mkdir(parents=True)
    cols = "search_id,fetched_at_utc,kind,slot,origin,departure_date,status,error"
    rows = [
        "a,2026-11-28T10:00:00Z,panel,P1,MXP,2027-09-03,ok,",
        "b,2026-11-28T10:00:00Z,panel,P2,MXP,2027-10-15,error,beyond_horizon",
        "c,2026-11-28T10:00:00Z,sweep,,MXP,2027-09-01,error,actor_run_failed",
        "c,2026-11-28T10:09:00Z,sweep,,MXP,2027-09-01,ok,",  # retry riuscito, stesso search_id
        "d,2026-11-28T10:00:00Z,sweep,,GOA,2027-09-01,error,actor_run_failed",
        "e,2026-11-28T10:00:00Z,panel,P0,MXP,2026-05-14,error,past_departure",
    ]
    (d / "2026-11.csv").write_text("\n".join([cols, *rows]) + "\n")
    s = _summary(tmp_path)
    assert s["searches"] == {
        "planned": 5,
        "ok": 2,
        "empty": 0,
        "horizon": 2,  # oltre orizzonte + partenza passata
        "error": 1,
        "launched": 3,
    }
    assert s["collection_days"] == 1
    by = {x["slot"]: x for x in s["slots"]}
    assert by["P1"]["active"] and by["P1"]["first_ok"] == "2026-11-28"
    assert not by["P2"]["active"] and by["P2"]["available_from"] < by["P2"]["return"]
    assert s["sweep"]["dates"] > 0 and s["panel_variants"] > 0


def test_assets_are_cache_busted(tmp_path):
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text(
        '<link href="style.css"><script src="app.js"></script>'
    )
    (tmp_path / "site" / "style.css").write_text("a{}")
    (tmp_path / "site" / "app.js").write_text("1")
    build(tmp_path, tmp_path / "o")
    html = (tmp_path / "o" / "index.html").read_text()
    assert 'href="style.css?v=' in html and 'src="app.js?v=' in html
    # stesso contenuto -> stessa versione; contenuto diverso -> versione diversa
    build(tmp_path, tmp_path / "o2")
    assert (tmp_path / "o2" / "index.html").read_text() == html
    (tmp_path / "site" / "app.js").write_text("2")
    build(tmp_path, tmp_path / "o3")
    assert (tmp_path / "o3" / "index.html").read_text() != html


def test_pvg_series_separate_from_icn(cfg, tmp_path):
    store = Store(tmp_path)
    run_searches(cfg.panel_specs(), cfg, store, FakeSource(), now=NOW)
    d = build_data(tmp_path)
    labels = {s["label"] for s in d["panel"]}
    assert {"MXP eco 2pax", "MXP→PVG eco 2pax"} <= labels
    assert not any("PE" in lbl for lbl in labels)
    assert {(o["origin"], o["destination"]) for o in d["overview"]} == {
        ("MXP", "ICN"),
        ("MXP", "PVG"),
        ("GOA", "ICN"),
    }


def test_unpriced_flights_are_saved_but_ignored(cfg, tmp_path):
    """Diretti senza prezzo (visti il 2027-01-01 su MXP-PVG): né dashboard né alert devono rompersi."""
    from amon_sul.alerts import find_new_minima

    class Unpriced(FakeSource):
        def search(self, spec):
            items, err = super().search(spec)
            first = next(i for i in items if i["recordType"] == "flight")
            first.update(price=None, pricePerPassenger=None, stops=0, layovers=[])
            return items, err

    specs = [s for s in cfg.panel_specs() if s.slot == "P1" and s.origin == "MXP"]
    run_searches(specs, cfg, Store(tmp_path), Unpriced(), now=NOW)
    saved = (tmp_path / "data/apify/itineraries/2026-11.csv").read_text()
    assert ",1," in saved and ",,," in saved  # la riga senza prezzo resta nei dati
    assert find_new_minima(tmp_path, NOW) == []
    panel = build_data(tmp_path)["panel"]
    assert panel and all(p["price"] > 0 for s in panel for p in s["points"])
