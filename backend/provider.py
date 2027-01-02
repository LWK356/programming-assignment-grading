"""按服务实例计数。名单、提示词、源代码、回答和密钥均不进入状态接口。"""

import threading
from collections import deque

from .model import LocalModel, ModelError
from .siliconflow import SiliconFlow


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
    """一次服务实例一组统计。并行生成候选时，额度检查和计数在同一把锁内。"""

    def __init__(self, transport: LocalModel | SiliconFlow):
        self._transport = transport
        self.name = transport.name
        self.kind = transport.provider
        self.width = 1 if self.kind == "cloud" else 4
        self.limit = transport.request_limit
        self._lock = threading.Lock()
        self._attempts = 0
        self._valid = 0
        self._note = ""
        self._recent = deque(maxlen=12)
        self._why = (
            "尚未实际推理，请先分析一道合成题。" if self.name else "本地规则模式，模型未启用。"
        )

    def status(self):
        status = self._transport.status()
        if self.kind == "cloud":
            with self._lock:
                status.update(ok=bool(self._valid) and not self._why, why=self._why)
        return {**status, "provider": self.kind}

    def teacher_status(self):
        with self._lock:
            return {
                "name": self.name,
                "provider": self.kind,
                "configured": bool(self.name),
                "ok": bool(self.name) and not self._why,
                "why": self._why or self._note,
                "attempts": self._attempts,
                "valid_responses": self._valid,
                "request_limit": self.limit,
            }

    def metrics(self):
        with self._lock:
            return {
                "attempts": self._attempts,
                "valid_responses": self._valid,
                "window": "process",
                "request_limit": self.limit,
                "recent": list(self._recent),
            }

    def ask(self, messages, schema, **kwargs):
        if not self.name:
            raise ModelError("未启用模型，请选择 CPU 规划或教师手动试改")
        fields = schema["properties"]
        stage = "suggest" if "feedback" in fields else "repair" if "code" in fields else "plan"
        with self._lock:
            if self.limit is not None and self._attempts >= self.limit:
                self._why = "本次启动的模型请求次数已达上限。"
                raise ModelError(self._why)
            self._attempts += 1
            number = self._attempts
        try:
            doc, metric = self._transport.ask(messages, schema, **kwargs)
        except ModelError as exc:
            with self._lock:
                self._why, self._note = str(exc), ""
                self._recent.appendleft(
                    {
                        "number": number,
                        "stage": stage,
                        "valid": False,
                        "ms": None,
                        "prompt": None,
                        "tokens": None,
                        "notice": self._why,
                    }
                )
            raise
        note = metric.pop("note", "")
        valid = matches(doc, schema)
        invalid_draft = (
            valid and "feedback" in fields and not 1 <= len(doc["feedback"].strip()) <= 1200
        )
        with self._lock:
            self._valid += int(valid)
            self._why, self._note = "", note
            if not valid:
                self._why = (
                    "最近一次返回有条目不合约定，已拦截，请核对其余内容。"
                    if stage == "plan"
                    else "最近一次返回的结构不完整，请核对或改用本地规则。"
                )
            if invalid_draft:
                self._why = "模型评语为空或超过 1200 字，请重试或选择本地模板。"
            self._recent.appendleft(
                {
                    "number": number,
                    "stage": stage,
                    "valid": valid,
                    "ms": metric.get("ms"),
                    "prompt": metric.get("prompt"),
                    "tokens": metric.get("tokens"),
                    "notice": self._why or note,
                }
            )
        # 规划由 planning.py 逐项校验，个别条目不合格只拦截该条，不丢弃整份方案。
        if not valid and stage != "plan":
            raise ModelError("模型未按约定返回结构化 JSON")
        return doc, metric
