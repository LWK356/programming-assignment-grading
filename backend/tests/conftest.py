"""每条测试重新装入题包，不共用报告或模型配置。"""

import json
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from backend.app import create_app
from backend.selfcheck import temporary_server


@pytest.fixture
def batch():
    p = Path(__file__).resolve().parents[1] / "examples" / "scan-first.json"
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture
def expected():
    def read(name):
        p = Path(__file__).parent / "contract" / f"{name}.json"
        return json.loads(p.read_text(encoding="utf-8"))

    return read


@pytest.fixture
def open_client():
    @contextmanager
    def start(app):
        with (
            temporary_server(app) as port,
            httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=60, trust_env=False
            ) as client,
        ):
            yield client

    return start


@pytest.fixture
def api(open_client):
    with open_client(create_app()) as client:
        yield client
