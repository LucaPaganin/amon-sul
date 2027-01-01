import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from amon_sul.config import load_config

FIX = Path(__file__).parent / "fixtures"


def fixture(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


# date fisse per i test di comportamento: coerenti con NOW e con le fixture, indipendenti dalle
# date scelte in config.yaml (verificate in test_config.py)
SLOTS = {
    "A0": date(2027, 4, 16),
    "P0": date(2027, 5, 14),
    "P1": date(2027, 9, 3),
    "P2": date(2027, 10, 15),
    "P3": date(2027, 11, 5),
}


@pytest.fixture
def cfg():
    return replace(load_config(), panel_slots=SLOTS)


@pytest.fixture
def real_cfg():
    return load_config()


class FakeSource:
    """Restituisce le fixture reali (M0, 2026-11-28) in base a origine/cabina/pax."""

    def __init__(self, fail_first=0):
        self.calls = []
        self.fail_first = fail_first

    def search(self, spec):
        self.calls.append(spec)
        if self.fail_first:
            self.fail_first -= 1
            return [], "actor_run_failed"
        if spec.destination == "PVG":
            return fixture("mxp_pvg_p1_eco_2pax.json"), ""
        o = "goa" if spec.origin == "GOA" else "mxp"
        cab = "pe" if spec.cabin == "premium_economy" else "eco"
        return fixture(f"{o}_p1_{cab}_{spec.adults}pax.json"), ""


NOW = datetime(2026, 11, 28, 22, 0, tzinfo=UTC)
TODAY = date(2026, 11, 28)
