import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from amon_sul.config import ConfigError, load_config
from amon_sul.jobs import travelpayouts as job
from amon_sul.sources import travelpayouts as tp

FIX = Path(__file__).parent / "fixtures" / "travelpayouts_prices_for_dates_MXP_ICN_2027-09.json"
NOW = datetime(2026, 12, 1, 4, 17, tzinfo=UTC)


def offers():
    return tp.parse_response(json.loads(FIX.read_text()))


def fake_fetch(calls):
    def fetch(origin, dest, month, **kw):
        calls.append((origin, dest, month))
        return offers()

    return fetch


def read(path):
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def test_parse_sorted_and_typed():
    o = offers()
    assert [x.departure_date for x in o] == ["2027-09-03", "2027-09-10"]
    assert o[0].price_eur == 812.0 and o[0].transfers == 0 and o[1].return_date == "2027-09-25"


def test_parse_failure_raises():
    with pytest.raises(tp.TravelpayoutsError):
        tp.parse_response({"success": False, "error": "bad token"})


def test_missing_token(monkeypatch):
    monkeypatch.delenv("TRAVELPAYOUTS_TOKEN", raising=False)
    with pytest.raises(tp.TravelpayoutsError):
        tp.fetch_month("MXP", "ICN", "2027-09")


def test_six_calls_and_idempotent(tmp_path):
    cfg = load_config()
    calls = []
    c1 = job.run(cfg, tmp_path, now=NOW, fetch=fake_fetch(calls))
    assert len(calls) == 6 and c1["ok"] == 6
    rows = read(tmp_path / "travelpayouts" / "2026-12.csv")
    assert len(rows) == 12 and rows[0]["endpoint"] == "prices_for_dates"
    c2 = job.run(cfg, tmp_path, now=NOW, fetch=fake_fetch(calls))
    assert len(calls) == 6 and c2["skipped"] == 6
    assert len(read(tmp_path / "travelpayouts" / "2026-12.csv")) == 12


def test_error_is_data_and_retried(tmp_path):
    cfg = load_config()

    def boom(*a, **k):
        raise tp.TravelpayoutsError("errore HTTP: ReadTimeout")

    c = job.run(cfg, tmp_path, now=NOW, fetch=boom)
    assert c["error"] == 6
    rows = read(tmp_path / "travelpayouts" / "2026-12.csv")
    assert len(rows) == 6 and {r["status"] for r in rows} == {"error"}
    c = job.run(cfg, tmp_path, now=NOW, fetch=fake_fetch([]))
    assert c["ok"] == 6


def test_empty_is_row(tmp_path):
    c = job.run(load_config(), tmp_path, now=NOW, fetch=lambda *a, **k: [])
    assert c["empty"] == 6


def test_bad_config(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(
        "currency: EUR\nmarket: it\ntravelpayouts: {origins: [XX], destination: ICN, months: ['2027-09'], limit: 10}\n"
    )
    with pytest.raises(ConfigError):
        load_config(p)


def test_http_status_in_error(monkeypatch):
    import httpx

    transport = httpx.MockTransport(lambda req: httpx.Response(401, json={}))
    with httpx.Client(transport=transport) as c, pytest.raises(tp.TravelpayoutsError, match="401"):
        tp.fetch_month("MXP", "ICN", "2027-09", token="x", client=c)


def test_truncation_warning(tmp_path, capsys):
    cfg = load_config()
    job.run(cfg, tmp_path, now=NOW, fetch=lambda *a, **k: offers() * 500)
    assert "possibile troncamento" in capsys.readouterr().err


def test_real_empty_response_fixture():
    real = FIX.with_name("travelpayouts_prices_for_dates_MXP_ICN_2027-09_empty.json")
    assert tp.parse_response(json.loads(real.read_text())) == []
