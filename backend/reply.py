"""整理云端回复。JSON 模式只保证语法，字段类型仍会跑偏，例如把参数数组直接写成数组。

只做不改变含义的转换，并说明动过哪些字段。还原不了时报出字段和类型，不回显模型原文。
"""

from .codec import decode
from .engine.spec import dump
from .model import ReplyError

KINDS = {dict: "对象", list: "数组", str: "字符串", bool: "布尔值", type(None): "null"}


def _text(value):
    """约定是一段文字，模型却分条返回时按行接回。代码被拆成多行也同样处理。"""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        value = list(value.values())
    parts = [_text(item) for item in value] if isinstance(value, list) else []
    return "\n".join(parts) if parts and None not in parts else None


def _item(value, rule):
    """数组中的一项。直接写成数组的参数转回 JSON 文本，对象只留约定的键。"""
    if rule["type"] == "string":
        return value if isinstance(value, str) else dump(value)
    if isinstance(value, dict):
        return {key: child for key, child in value.items() if key in rule["properties"]}
    return value


def read(raw, schema):
    """返回约定的字段和整理说明。说明为空，表示模型原样符合约定。"""
    body = raw.rpartition("</think>")[2]
    body = body[body.find("{") : body.rfind("}") + 1]
    try:
        doc = decode(body)
    except (ValueError, RecursionError):
        raise ReplyError("云端返回的内容无法按 JSON 解析，可改用本地规则或稍后再试。") from None
    fields, result = schema["properties"], {}
    changed = ["JSON 外的文字"] if body != raw.strip() else []
    if doc.keys() - fields.keys():
        changed.append("多余字段")
    for name, rule in fields.items():
        value = doc.get(name)
        if rule["type"] == "string":
            fixed = _text(value)
            if fixed is None:
                found = "是" + KINDS.get(type(value), "数字") if name in doc else "缺失"
                raise ReplyError(
                    f"云端返回的 JSON 不符合约定，{name} 应为字符串，实际{found}。"
                    "可改用本地规则或稍后再试。"
                )
        else:
            items = value if isinstance(value, list) else [] if value in (None, "") else [value]
            fixed = [_item(item, rule["items"]) for item in items]
        if fixed != value:
            changed.append(name)
        result[name] = fixed
    note = "已整理返回格式：" + "、".join(changed) + "。候选仍需核对。" if changed else ""
    return result, note
