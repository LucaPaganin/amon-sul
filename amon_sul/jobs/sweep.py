"""Sweep settimanale (SPEC §4.2): python -m amon_sul.jobs.sweep"""

import sys

from amon_sul.runner import main

if __name__ == "__main__":
    sys.exit(main("sweep", lambda cfg: cfg.sweep_specs()))
