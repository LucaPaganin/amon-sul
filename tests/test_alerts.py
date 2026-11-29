import logging
from datetime import timedelta

from amon_sul import alerts
from amon_sul.runner import run_searches
from amon_sul.store import Store
from tests.conftest import NOW, FakeSource


def _seed(cfg, tmp_path, when):
    specs = [s for s in cfg.panel_specs() if s.slot == "P1" and s.origin == "MXP"][:1]
    run_searches(specs, cfg, Store(tmp_path), FakeSource(), now=when)


def test_no_alert_on_first_observation(cfg, tmp_path):
    _seed(cfg, tmp_path, NOW)
    assert alerts.find_new_minima(tmp_path, NOW) == []


def test_new_min_detected(cfg, tmp_path):
    _seed(cfg, tmp_path, NOW - timedelta(days=1))
    _seed(cfg, tmp_path, NOW)
    # stessi prezzi: nessun nuovo minimo
    assert alerts.find_new_minima(tmp_path, NOW) == []
    # abbasso artificialmente il prezzo di ieri -> oggi non è minimo; alzo ieri -> sì
    import csv

    p = tmp_path / "data/apify/itineraries/2026-11.csv"
    rows = list(csv.DictReader(p.open()))
    old = {
        r["search_id"]
        for r in csv.DictReader((tmp_path / "data/apify/searches/2026-11.csv").open())
        if r["fetched_at_utc"] < NOW.strftime("%Y-%m-%dT00")
    }
    for r in rows:
        if r["search_id"] in old:
            r["price_total_eur"] = float(r["price_total_eur"]) + 100
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    found = alerts.find_new_minima(tmp_path, NOW)
    assert len(found) == 1 and found[0].type == "new_min" and found[0].price_eur == 1328
    assert "totale 1328 EUR, 664 EUR a persona" in found[0].text  # come la dashboard


def test_failure_alert_rules():
    assert alerts.failure_alert("panel", 4, 4, 0, "r") is None
    assert alerts.failure_alert("panel", 0, 0, 0, "r") is None  # tutto già raccolto/orizzonte
    assert alerts.failure_alert("panel", 4, 0, 4, "r").type == "run_failed"
    assert alerts.failure_alert("panel", 4, 3, 1, "r") is not None


def test_missing_telegram_secrets_only_warns(monkeypatch, caplog, tmp_path):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    with caplog.at_level(logging.WARNING):
        sent = alerts.dispatch(tmp_path, [alerts.Alert("run_failed", "panel", "x")], NOW, 24)
    assert sent == 0 and "Telegram" in caplog.text
    assert not (tmp_path / "data/alerts/log.csv").exists()  # non registrato: nessun cooldown


def test_cooldown(monkeypatch, tmp_path):
    monkeypatch.setattr(alerts, "send_telegram", lambda text, client=None: True)
    a = alerts.Alert("new_min", "k", "t", 100.0)
    assert alerts.dispatch(tmp_path, [a], NOW, 24) == 1
    assert alerts.dispatch(tmp_path, [a], NOW + timedelta(hours=5), 24) == 0
    assert alerts.dispatch(tmp_path, [a], NOW + timedelta(hours=25), 24) == 1


def test_telegram_send_ok(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")

    class R:
        def raise_for_status(self):
            pass

    class C:
        def post(self, url, json, timeout):
            assert "/bott/sendMessage" in url and json["chat_id"] == "1"
            return R()

    assert alerts.send_telegram("ciao", C()) is True
