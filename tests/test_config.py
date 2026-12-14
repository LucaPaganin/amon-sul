from datetime import date

import pytest
import yaml

from amon_sul.config import ConfigError, load_config


def test_panel_and_sweep_counts(cfg):
    assert len(cfg.panel_specs()) == 15  # SPEC §4.1: 5 slot × (2 MXP + 1 GOA), solo 2 pax
    assert len(cfg.sweep_specs()) == 52  # SPEC §4.2
    assert all((s.return_date - s.departure).days == 14 for s in cfg.panel_specs())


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
