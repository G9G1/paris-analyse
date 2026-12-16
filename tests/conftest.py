import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from paris.__main__ import charger_config  # noqa: E402


@pytest.fixture
def cfg():
    return charger_config(RACINE / "config.yaml")


@pytest.fixture
def dossier_exemples():
    return RACINE / "exemples"
