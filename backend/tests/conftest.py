from contextlib import contextmanager

import httpx
import pytest
from backend.selfcheck import temporary_server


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
def batch():
    import json
    from pathlib import Path

    p = Path(__file__).resolve().parents[1] / "examples" / "scan-first.json"
    return json.loads(p.read_text(encoding="utf-8"))
