"""ApifySource con un ApifyClient finto: nessuna chiamata di rete."""

from types import SimpleNamespace

import pytest

from amon_sul.sources import apify as mod
from amon_sul.sources.apify import ApifySource, parse_items
from tests.conftest import fixture


class FakeActor:
    def __init__(self, run, calls):
        self.run, self.calls = run, calls

    def call(self, **kw):
        self.calls.append(kw)
        if isinstance(self.run, Exception):
            raise self.run
        return self.run


class FakeClient:
    def __init__(self, run, items=()):
        self.run, self.items, self.calls = run, items, []

    def actor(self, actor_id):
        assert actor_id == "clearpath/google-flights-scraper"
        return FakeActor(self.run, self.calls)

    def dataset(self, ds_id):
        assert ds_id == "ds1"
        return SimpleNamespace(list_items=lambda: SimpleNamespace(items=self.items))


def make(cfg, client):
    src = ApifySource.__new__(ApifySource)
    src._client, src._cfg, src._timeout = client, cfg, 120
    return src


def test_success(cfg):
    items = fixture("mxp_p1_eco_2pax.json")
    run = SimpleNamespace(status="SUCCEEDED", default_dataset_id="ds1")
    client = FakeClient(run, items)
    spec = cfg.panel_specs()[0]
    out, err = make(cfg, client).search(spec)
    assert err == "" and parse_items(out, spec, cfg).status == "ok"
    sent = client.calls[0]
    assert sent["run_input"]["adults"] == spec.adults and sent["logger"] is None
    assert sent["max_total_charge_usd"] > 0


@pytest.mark.parametrize("status", ["FAILED", "TIMED-OUT", "RunStatus.FAILED"])
def test_failed_run_is_error_string(cfg, status):
    run = SimpleNamespace(status=status, default_dataset_id="ds1")
    out, err = make(cfg, FakeClient(run)).search(cfg.panel_specs()[0])
    assert out == [] and err.startswith("actor_run_")


def test_exception_and_none_run(cfg):
    out, err = make(cfg, FakeClient(TypeError("boom"))).search(cfg.panel_specs()[0])
    assert out == [] and err.startswith("TypeError")
    out, err = make(cfg, FakeClient(None)).search(cfg.panel_specs()[0])
    assert out == [] and err.startswith("actor_run_")


def test_missing_token(cfg, monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    with pytest.raises(RuntimeError):
        mod.ApifySource(cfg)
