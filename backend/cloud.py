"""Team83 可选开发适配器。仅在命令行显式选择后安装，密钥不出服务进程。"""

import http.client
import time
from dataclasses import dataclass, field

from .codec import decode
from .engine.spec import dump
from .model import MAX_RESPONSE, ModelError, _ms, _tokens


@dataclass(frozen=True)
class CloudModel:
    secret: str = field(repr=False)
    request_limit: int = 20
    timeout: int = 90
    fmt: str = "json"
    name = "Qwen/Qwen3-8B"
    provider = "cloud"

    def __post_init__(self):
        if not self.secret or not all("!" <= c <= "~" for c in self.secret):
            raise ValueError("需要有效的开发密钥")
        if (
            self.request_limit < 1
            or not 1 <= self.timeout <= 300
            or self.fmt not in ("json", "prompt")
        ):
            raise ValueError("请检查云端请求上限、格式和超时设置")

    def status(self):
        # 老的 /api/tasks 只报告本机 SGLang，不能把云端可用性混在其中。
        return {"ok": False, "name": "", "why": "新版教师台单独配置模型。旧接口未启用本机 SGLang。"}

    def _send(self, payload):
        # 固定收件方，不接受浏览器传入 URL，不读取代理，也不跟随重定向。
        conn = http.client.HTTPSConnection("api.siliconflow.cn", timeout=self.timeout)
        try:
            conn.request(
                "POST",
                "/v1/chat/completions",
                dump(payload).encode("utf-8"),
                {"Content-Type": "application/json", "Authorization": "Bearer " + self.secret},
            )
            response = conn.getresponse()
            if response.status != 200:
                raise ModelError(f"云端请求 HTTP {response.status}，请检查服务或改用本地规则")
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ModelError("云端返回内容过大")
            return raw
        except (OSError, http.client.HTTPException) as exc:
            raise ModelError("云端连接失败或超时，请改用本地规则") from exc
        finally:
            conn.close()

    def ask(self, messages, schema, *, temp=0, max_tokens=1100, seed=None):
        first, *rest = messages
        instruction = (
            "只返回符合以下 JSON Schema 的一个对象，不含分析、Markdown 或额外字段。" + dump(schema)
        )
        payload = {
            "model": self.name,
            "messages": [{**first, "content": first["content"] + "\n" + instruction}, *rest],
            "stream": False,
            "enable_thinking": False,
            "temperature": temp,
            "max_tokens": max_tokens,
        }
        if self.fmt == "json":
            payload["response_format"] = {"type": "json_object"}
        start = time.monotonic()
        try:
            result = decode(self._send(payload))
            raw = result["choices"][0]["message"]["content"]
            if not isinstance(raw, str):
                raise ValueError
            doc = decode(raw)
            usage = result.get("usage")
        except (KeyError, TypeError, IndexError, ValueError, RecursionError) as exc:
            raise ModelError("云端未返回约定的 JSON，请重试或使用规则") from exc
        return doc, {
            "ms": _ms(start),
            "prompt": _tokens(usage, "prompt_tokens"),
            "tokens": _tokens(usage, "completion_tokens"),
            "cached": None,
        }
