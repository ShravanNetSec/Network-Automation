from __future__ import annotations

from pathlib import Path

import pytest
from p01_netbox_sot.model import Seed, load_seed

PROJECT = Path(__file__).resolve().parents[1]
SEED = PROJECT / "data" / "lab-seed.yml"


@pytest.fixture
def seed() -> Seed:
    return load_seed(SEED)
