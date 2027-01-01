from datetime import date

import pytest
import yaml

from amon_sul.config import ConfigError, load_config


def test_panel_and_sweep_counts(real_cfg):
    specs, sweep = real_cfg.panel_specs(), real_cfg.sweep_specs()
    assert len(specs) == 12  # SPEC §4.1: 4 slot × (MXP-ICN + GOA-ICN + MXP-PVG), solo 2 pax
    assert len(sweep) == 32  # SPEC §4.2: 16 date × 2 origini
    assert all((s.departure.year, s.departure.month) == (2027, 10) for s in specs + sweep)
    assert all((s.return_date - s.departure).days == 14 for s in specs)
    # tutte le date sono già in vendita quando parte la raccolta di ottobre
    assert not any(real_cfg.beyond_horizon(s, date(2027, 1, 1)) for s in specs + sweep)


def test_horizon(cfg):
    p2 = next(s for s in cfg.panel_specs() if s.slot == "P2")
    assert cfg.beyond_horizon(p2, date(2026, 11, 28))  # ritorno 29/10/2027 > oggi+330
    assert not cfg.beyond_horizon(p2, date(2026, 12, 3))
    # misurato il 2026-11-28: ritorno 24/10/2027 ok, 25/10/2027 fallisce
    assert date(2026, 11, 28).toordinal() + 330 == date(2027, 10, 24).toordinal()


def test_invalid_config(tmp_path):
    raw = yaml.safe_load(open("config.yaml"))
    raw["panel"]["variants"]["MXP"][0]["cabin"] = "business"
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(raw))
    with pytest.raises(ConfigError):
        load_config(p)


def test_pvg_route_and_no_premium_economy(real_cfg):
    specs = real_cfg.panel_specs()
    pvg = [s for s in specs if s.destination == "PVG"]
    assert len(pvg) == 4 and {(s.origin, s.cabin, s.adults) for s in pvg} == {("MXP", "economy", 2)}
    assert {s.departure for s in pvg} == {s.departure for s in specs if s.origin == "GOA"}
    assert all(s.destination == "ICN" for s in specs if s.destination != "PVG")
    assert all(s.cabin == "economy" for s in specs)


def test_only_two_passengers(real_cfg):
    assert {s.adults for s in real_cfg.panel_specs()} == {2}
