"""每条测试重新装入题包，不共用报告或模型配置。"""

import json
from pathlib import Path

import pytest


@pytest.fixture
def batch():
    p = Path(__file__).resolve().parents[1] / "examples" / "scan-first.json"
    return json.loads(p.read_text(encoding="utf-8"))
