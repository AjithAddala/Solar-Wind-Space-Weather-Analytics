"""Make streamlit_app/ importable from the tests without installing anything.

Streamlit puts the script's own directory on sys.path when it runs app.py, so
the modules import each other by bare name. pytest doesn't, hence this.
"""
import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


@pytest.fixture(scope='session')
def repo_root() -> Path:
    return APP_DIR.parent
