from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from botc_helper.config import Settings
from botc_helper.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        dummy_delay_min=0.0,
        dummy_delay_max=0.0,
        rate_limit_enabled=False,
    )


@pytest.fixture
def app(test_settings: Settings):
    return create_app(test_settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
