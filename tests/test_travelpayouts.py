import httpx
import pytest

from amon_sul.config import DEFAULT_CONFIG, ConfigError, load_config
from amon_sul.sources.travelpayouts import LIMIT, TravelpayoutsSource, parse_response
from tests.conftest import fixture


def source(handler):
    return TravelpayoutsSource(
        token="SECRET", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_real_response_with_data():
    rows = parse_response(fixture("travelpayouts_MIL_SEL_2027-03.json"), "MIL", "SEL")
    assert [r["price_eur"] for r in rows] == [329, 348, 352, 408]
    assert rows[0]["airline"] == "MU" and rows[0]["transfers"] == 1
    assert rows[0]["departure_date"] == "2027-03-16"
    assert rows[0]["return_date"] == "" and rows[0]["found_at"] == ""


def test_real_empty_response():
    assert parse_response(fixture("travelpayouts_MXP_ICN_2027-09_empty.json"), "MXP", "ICN") == []


def test_token_in_header_not_in_url():
    seen = {}

    def handler(req):
        seen["url"], seen["hdr"] = str(req.url), req.headers.get("X-Access-Token")
        return httpx.Response(200, json=fixture("travelpayouts_MIL_SEL_2027-03.json"))

    rows = source(handler).month("MIL", "SEL", "2027-03", 14)
    assert len(rows) == 4 and seen["hdr"] == "SECRET" and "SECRET" not in seen["url"]


def test_http_error_has_status_and_no_secret():
    rows = source(lambda req: httpx.Response(401, json={})).month("MXP", "ICN", "2027-09", 14)
    assert rows[0]["status"] == "error" and rows[0]["error"] == "HTTP 401"
    assert "SECRET" not in rows[0]["error"] and "http" not in rows[0]["error"].lower()[5:]


def test_truncation_warning(caplog):
    one = fixture("travelpayouts_MIL_SEL_2027-03.json")["data"][0]
    payload = {"success": True, "data": [one] * LIMIT}
    with caplog.at_level("WARNING", logger="amon_sul"):
        source(lambda req: httpx.Response(200, json=payload)).month("MXP", "ICN", "2027-09", 14)
    assert "possibile troncamento" in caplog.text


class FakeTp:
    def __init__(self, by_origin):
        self.by_origin, self.calls = by_origin, []

    def month(self, origin, destination, month, stay_days):
        self.calls.append((origin, destination, month))
        return self.by_origin.get(origin, [])


def _read(tmp_path):
    import csv

    paths = sorted((tmp_path / "data" / "travelpayouts").glob("*.csv"))
    return [r for p in paths for r in csv.DictReader(p.open(newline=""))]


def test_job_writes_empty_rows_and_extra_route(tmp_path, monkeypatch):
    from amon_sul.jobs import travelpayouts as job

    monkeypatch.chdir(tmp_path)
    src = FakeTp(
        {"MIL": parse_response(fixture("travelpayouts_MIL_SEL_2027-03.json"), "MIL", "SEL")}
    )
    assert job.main(tmp_path, src) == 0
    assert len(src.calls) == 11  # MXP 3 + GOA 3 + MIL 5 mesi (include 2027-03 e 2027-05)
    rows = _read(tmp_path)
    empties = [r for r in rows if r["status"] == "empty"]
    assert len(empties) == 6 and {r["origin"] for r in empties} == {"MXP", "GOA"}
    assert (
        sum(r["status"] == "ok" and r["origin"] == "MIL" for r in rows) == 4
    )  # il fake restituisce le stesse 4 offerte per ogni mese: dedup
    # idempotente
    job.main(tmp_path, src)
    assert len(_read(tmp_path)) == len(rows)


def test_extra_route_not_in_dashboard(tmp_path):
    from datetime import UTC, datetime

    from amon_sul.site_build import build_data
    from amon_sul.store import Store

    rows = parse_response(fixture("travelpayouts_MIL_SEL_2027-03.json"), "MIL", "SEL")
    Store(tmp_path).write_travelpayouts(rows, datetime(2026, 11, 29, 12, tzinfo=UTC))
    d = build_data(tmp_path)
    assert d["travelpayouts"] == []  # fuori dai grafici principali
    ctl = {(c["departure"]): c for c in d["travelpayouts_control"]}
    assert set(ctl) == {"2027-03-14", "2027-03-16", "2027-03-22", "2027-03-25"}
    c = ctl["2027-03-16"]
    assert (c["origin"], c["destination"], c["price"], c["airline"]) == ("MIL", "SEL", 329.0, "MU")
    assert c["return"] == "" and c["transfers"] == "1"


def test_rows_use_query_codes_not_response_codes():
    # la risposta reale ha origin=MIL/destination=SEL con aeroporti MXP/ICN
    rows = parse_response(fixture("travelpayouts_MIL_SEL_2027-03.json"), "MXP", "ICN")
    assert {(r["origin"], r["destination"]) for r in rows} == {("MXP", "ICN")}


def test_config_routes_and_month_override(tmp_path):
    cfg = load_config()
    by = {(r.origin, r.destination): r for r in cfg.tp_routes}
    assert by[("MXP", "ICN")].months == ("2027-09", "2027-10", "2027-11")  # default
    assert {"2027-03", "2027-05"} <= set(by[("MIL", "SEL")].months)  # override della rotta
    assert sum(len(r.months) for r in cfg.tp_routes) == 11

    text = DEFAULT_CONFIG.read_text()
    for bad in ("{origin: MXP, destination: ICN}", '"2027-09"'):
        p = tmp_path / "c.yaml"
        p.write_text(text.replace(bad, bad.replace("MXP", "mxp").replace("2027-09", "2027-13"), 1))
        with pytest.raises(ConfigError):
            load_config(p)


def test_config_rejects_duplicate_months(tmp_path):
    text = DEFAULT_CONFIG.read_text().replace(
        '["2027-09", "2027-10", "2027-11"]', '["2027-09", "2027-09"]', 1
    )
    p = tmp_path / "c.yaml"
    p.write_text(text)
    with pytest.raises(ConfigError, match="duplicati"):
        load_config(p)
