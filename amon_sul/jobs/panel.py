"""Pannello giornaliero (SPEC §4.1): python -m amon_sul.jobs.panel"""

import sys

from amon_sul.runner import main

if __name__ == "__main__":
    sys.exit(main("panel", lambda cfg: cfg.panel_specs()))
