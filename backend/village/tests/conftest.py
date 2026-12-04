import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def snap():
    from backend.village.schemas import VillageSnapshot

    return VillageSnapshot.model_validate(load("snapshot_th12_sample"))


@pytest.fixture
def war():
    from backend.village.schemas import WarWindow

    return WarWindow.model_validate(load("war_window"))


@pytest.fixture
def war_earlier():
    from backend.village.schemas import WarWindow

    return WarWindow.model_validate(load("war_window_earlier"))
