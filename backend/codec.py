"""HTTP 和模型共用的严格 JSON 入口。避免相同学生编号被静默覆盖。"""

import json
import math


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("JSON 包含重复字段或重复提交编号")
        obj[key] = value
    return obj


def _value(value, depth=0):
    if depth > 32:
        raise ValueError("JSON 层级过深")
    if isinstance(value, dict):
        for key, child in value.items():
            key.encode("utf-8")
            _value(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _value(child, depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("JSON 数值超出范围")


def decode(raw: str | bytes):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    data = json.loads(raw, object_pairs_hook=_unique)
    _value(data)
    return data
