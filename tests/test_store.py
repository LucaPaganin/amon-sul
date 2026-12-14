import csv
import gzip
import json
from datetime import timedelta

from amon_sul.runner import run_searches
from amon_sul.store import Store, redact, search_id
from tests.conftest import NOW, TODAY, FakeSource


def rows(root, sub, month="2026-11"):
    with open(root / "data" / sub / f"{month}.csv", newline="") as f:
        return list(csv.DictReader(f))


def test_search_id_deterministic(cfg):
    s = cfg.panel_specs()[0]
    assert search_id(TODAY, s) == search_id(TODAY, s)
    assert search_id(TODAY, s) != search_id(TODAY + timedelta(days=1), s)


def test_panel_run_and_idempotency(cfg, tmp_path):
    store, src = Store(tmp_path), FakeSource()
    s1 = run_searches(cfg.panel_specs(), cfg, store, src, now=NOW, run_id="r1")
    # oggi (2026-11-28) sono prenotabili A0, P0 e P1 (12 ricerche); P2/P3 oltre l'orizzonte
    assert (s1.ok, s1.attempted, s1.beyond_horizon) == (9, 9, 6)
    n_search = len(rows(tmp_path, "apify/searches"))
    n_itin = len(rows(tmp_path, "apify/itineraries"))
    s2 = run_searches(cfg.panel_specs(), cfg, store, src, now=NOW, run_id="r2")
    assert s2.skipped == 15 and s2.attempted == 0 and len(src.calls) == 9
    assert len(rows(tmp_path, "apify/searches")) == n_search == 15
    assert len(rows(tmp_path, "apify/itineraries")) == n_itin == 90
    ids = [r["search_id"] for r in rows(tmp_path, "apify/searches")]
    assert len(set(ids)) == 15
    # priceHistory arriva solo dalle ricerche a 1 pax, non più eseguite (SPEC §11)
    assert not (tmp_path / "data/apify/price_history").exists()
    raws = list((tmp_path / "raw/apify/2026-11-28").glob("*.json.gz"))
    assert len(raws) == 9
    assert json.load(gzip.open(raws[0], "rt"))[0]["recordType"] == "search"


def test_horizon_rows_are_data(cfg, tmp_path):
    run_searches(cfg.panel_specs(), cfg, Store(tmp_path), FakeSource(), now=NOW)
    r = [x for x in rows(tmp_path, "apify/searches") if x["slot"] == "P2"]
    assert len(r) == 3 and all(x["status"] == "error" and x["error"] == "beyond_horizon" for x in r)
    assert all(x["dtd"] == "321" and x["schema_version"] == "1" for x in r)


def test_errors_are_data_and_retry(cfg, tmp_path):
    store, src = Store(tmp_path), FakeSource(fail_first=1)
    specs = [s for s in cfg.panel_specs() if s.slot == "P1"]
    s1 = run_searches(specs, cfg, store, src, now=NOW)
    assert (s1.errors, s1.ok) == (1, 2)
    err = [r for r in rows(tmp_path, "apify/searches") if r["status"] == "error"]
    assert len(err) == 1 and err[0]["error"] == "actor_run_failed" and err[0]["price_low"] == ""
    # secondo run stesso giorno: ritenta SOLO la ricerca in errore, righe ok non duplicate
    s2 = run_searches(specs, cfg, store, src, now=NOW)
    assert (s2.ok, s2.skipped) == (1, 2)
    assert len(rows(tmp_path, "apify/searches")) == 4  # 3 + riga di errore storica


def test_travelpayouts_idempotent(tmp_path):
    from amon_sul.sources.travelpayouts import parse_response
    from tests.tools import fixture_tp

    r = parse_response(fixture_tp(), "MXP", "ICN")
    store = Store(tmp_path)
    assert store.write_travelpayouts(r, NOW) == 2
    assert store.write_travelpayouts(r, NOW) == 0
    out = rows(tmp_path, "travelpayouts")
    assert out[0]["departure_date"] == "2027-09-03" and out[0]["return_date"] == "2027-09-17"
    assert out[0]["price_eur"] == "742" and out[0]["status"] == "ok"


def test_redact_masks_booking_tokens_recursively():
    items = [{"recordType": "itinerary", "bookingToken": "CjRI", "legs": [{"bookingToken": "x"}]}]
    out = redact(items)
    assert out[0]["bookingToken"] == "REDACTED"
    assert out[0]["legs"][0]["bookingToken"] == "REDACTED"
    assert out[0]["recordType"] == "itinerary"
    assert items[0]["bookingToken"] == "CjRI"  # l'input non viene modificato


def test_past_departure_is_skipped_without_error(cfg, tmp_path):
    from datetime import UTC, datetime

    later = datetime(2027, 5, 20, 5, 17, tzinfo=UTC)  # A0 (16/04) e P0 (14/05) sono già partite
    src = FakeSource()
    s = run_searches(cfg.panel_specs(), cfg, Store(tmp_path), src, now=later)
    assert s.past_departure == 6 and s.errors == 0 and s.attempted == 9
    r = [x for x in rows(tmp_path, "apify/searches", "2027-05") if x["slot"] == "P0"]
    assert len(r) == 3 and all(x["error"] == "past_departure" for x in r)
    assert len(src.calls) == 9  # l'actor non è chiamato per P0
    # nessun alert "raccolta problematica": gli skip non contano come errori
    from amon_sul.alerts import failure_alert

    assert failure_alert("panel", s.attempted, s.ok + s.empty, s.errors, "x") is None
    # idempotenza: secondo run lo stesso giorno non riscrive nulla
    s2 = run_searches(cfg.panel_specs(), cfg, Store(tmp_path), src, now=later)
    assert s2.skipped == 15 and s2.attempted == 0
