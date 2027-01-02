"""日光的本机 SGLang 接口。默认不联网，只有管理员在启动参数中显式启用。"""

import http.client
import logging
import re
import time
from dataclasses import dataclass

from .codec import decode
from .engine.spec import dump

log = logging.getLogger("edugrade.model")
MAX_RESPONSE = 2_000_000


class ModelError(Exception):
    """只包含允许返回给页面的原因。原始响应和提示词一律不写日志。"""


class ReplyError(ModelError):
    """服务正常，只是回复内容不合约定。单稿试改把它记为无效候选，不中断后续轮次。"""


@dataclass(frozen=True)
class LocalModel:
    name: str = ""
    port: int = 30000
    timeout: int = 120

    request_limit = None

    @property
    def provider(self):
        return "sglang" if self.name else "cpu"

    def __post_init__(self):
        if self.name and not re.fullmatch(r"[\w./-]{1,128}", self.name):
            raise ValueError("请使用简短的模型服务别名")
        if not 1 <= self.port <= 65535 or not 1 <= self.timeout <= 300:
            raise ValueError("模型端口需为 1 到 65535，超时需为 1 到 300 秒")

    def _request(self, payload=None) -> dict:
        if not self.name:
            raise ModelError("未启用本机模型，请选择 CPU 规划或教师手动试改")
        # 连接目标固定为本机。HTTPConnection 不读取代理环境，也不自动跟随重定向。
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=self.timeout if payload else min(3, self.timeout)
        )
        try:
            if payload is None:
                conn.request("GET", "/v1/models")
            else:
                conn.request(
                    "POST",
                    "/v1/chat/completions",
                    dump(payload).encode("utf-8"),
                    {"Content-Type": "application/json"},
                )
            response = conn.getresponse()
            if response.status != 200:
                raise ModelError(
                    f"模型 HTTP {response.status}，请检查模型别名、上下文和 json_schema 支持"
                )
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ModelError("SGLang 返回内容过大")
            data = decode(raw)
            if not isinstance(data, dict):
                raise ModelError("SGLang 返回格式异常")
            return data
        except TimeoutError as exc:
            raise ModelError("本机 SGLang 响应超时，请检查负载或切换到人工流程") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ModelError("SGLang 无响应，请检查本地端口或降低并发") from exc
        except (ValueError, RecursionError) as exc:
            raise ModelError("SGLang 返回的 JSON 格式异常") from exc
        finally:
            conn.close()

    def status(self):
        try:
            data = self._request().get("data")
            found = isinstance(data, list) and any(
                isinstance(item, dict) and item.get("id") == self.name for item in data
            )
            why = "" if found else "本机 SGLang 未列出配置的模型别名"
        except ModelError as exc:
            why = str(exc)
        return {"ok": not why, "name": self.name, "why": why}

    def ask(self, messages, schema, *, temp=0, max_tokens=1100, seed=None):
        payload = {
            "model": self.name,
            "messages": messages,
            "temperature": temp,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "edugrade", "schema": schema},
            },
        }
        if seed is not None:
            payload["seed"] = seed
        start = time.monotonic()
        stage = (
            "suggest"
            if "feedback" in schema["properties"]
            else ("plan" if seed is None else "repair")
        )
        try:
            result = self._request(payload)
            try:
                raw = result["choices"][0]["message"]["content"]
                if not isinstance(raw, str):
                    raise ValueError
                doc = decode(raw)
                if not isinstance(doc, dict) or set(doc) != set(schema["properties"]):
                    raise ValueError
            except (KeyError, TypeError, IndexError, ValueError, RecursionError) as exc:
                raise ModelError("模型未按约定返回结构化 JSON，请检查输出格式") from exc
        except ModelError:
            log.warning("model stage=%s status=failed ms=%d", stage, _ms(start))
            raise
        usage = result.get("usage")
        metric = {
            "ms": _ms(start),
            "prompt": _tokens(usage, "prompt_tokens"),
            "tokens": _tokens(usage, "completion_tokens"),
            "cached": _tokens(usage.get("prompt_tokens_details"), "cached_tokens")
            if isinstance(usage, dict)
            else None,
        }
        log.info(
            "model stage=%s status=received ms=%s prompt=%s tokens=%s cached=%s",
            stage,
            metric["ms"],
            metric["prompt"],
            metric["tokens"],
            metric["cached"],
        )
        return doc, metric


def _ms(start):
    return round((time.monotonic() - start) * 1000)


def _tokens(usage, key):
    n = usage.get(key) if isinstance(usage, dict) else None
    return n if type(n) is int and 0 <= n <= 10**9 else None
