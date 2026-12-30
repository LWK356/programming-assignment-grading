"""教师台三种模式。默认 CPU，已配置与实际调用成功分开记录。"""

import threading

from .cloud import CloudModel
from .model import LocalModel, ModelError


def matches(value, schema):
    """仅覆盖本项目使用的对象、数组、字符串和枚举。"""
    match schema["type"]:
        case "string":
            return isinstance(value, str) and ("enum" not in schema or value in schema["enum"])
        case "array":
            return isinstance(value, list) and all(matches(item, schema["items"]) for item in value)
        case "object":
            props = schema["properties"]
            return (
                isinstance(value, dict)
                and value.keys() == props.keys()
                and all(matches(value[key], rule) for key, rule in props.items())
            )
        case _:
            return False


class TeacherModel:
    """一次服务实例一组统计。并行生成候选时，额度检查和计数必须在同一把锁内。"""

    def __init__(self, transport: LocalModel | CloudModel):
        self._transport = transport
        self.name = transport.name
        self.kind = transport.provider
        self.width = 1 if self.kind == "cloud" else 4
        self.limit = transport.request_limit
        self._lock = threading.Lock()
        self._attempts = 0
        self._valid = 0
        self._why = (
            "尚未实际推理，请先分析一道合成题。" if self.name else "本地规则模式，模型未启用。"
        )

    def status(self):
        return self._transport.status()

    def teacher_status(self):
        with self._lock:
            return {
                "name": self.name,
                "provider": self.kind,
                "configured": bool(self.name),
                "ok": bool(self.name) and not self._why,
                "why": self._why,
                "attempts": self._attempts,
                "valid_responses": self._valid,
                "request_limit": self.limit,
            }

    def ask(self, messages, schema, **kwargs):
        if not self.name:
            raise ModelError("未启用本机模型，请选择 CPU 规划或教师手动试改")
        with self._lock:
            if self.limit is not None and self._attempts >= self.limit:
                self._why = "本次启动的模型请求次数已达上限。"
                raise ModelError(self._why)
            self._attempts += 1
        try:
            doc, metric = self._transport.ask(messages, schema, **kwargs)
        except ModelError as exc:
            with self._lock:
                self._why = str(exc)
            raise
        valid = matches(doc, schema)
        # valid_responses 沿用 Team83 的结构计数。状态栏还要说明草稿能否实际使用。
        invalid_draft = (
            valid
            and "feedback" in schema["properties"]
            and not 1 <= len(doc["feedback"].strip()) <= 1200
        )
        with self._lock:
            self._valid += int(valid)
            self._why = "" if valid else "最近一次返回的结构不完整，请核对或改用本地规则。"
            if invalid_draft:
                self._why = "模型评语为空或超过 1200 字，请重试或选择本地模板。"
        # 兼容 v1。本机读题的个别不合规探针仍交给 planning 逐条剔除并解释。
        if not valid and (self.kind == "cloud" or "summary" not in schema["properties"]):
            raise ModelError("模型未按约定返回结构化 JSON")
        return doc, metric
