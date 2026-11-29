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
    assert d["n_searches_ok"] == 4 and len(d["panel"]) == 4
    mxp2 = next(s for s in d["panel"] if s["label"] == "MXP eco 2pax")
    assert mxp2["slot"] == "P1" and mxp2["points"][0]["price"] == 664
    goa = next(s for s in d["panel"] if s["origin"] == "GOA")
    assert goa["points"][0]["price"] >= 798.5  # solo itinerari con layover >= 180 min
    assert d["travelpayouts"][0]["points"][0]["price"] == 742
    ov = next(o for o in d["overview"] if o["origin"] == "MXP")
    assert ov["current"] == ov["min"] == 664 and ov["n_points"] == 1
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
