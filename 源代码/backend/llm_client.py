"""DeepSeek（硅基流动 OpenAI 兼容）客户端，仅依赖 requests。"""
import json
import time

import requests

# 这些状态码通常是瞬时故障，值得在客户端内部重试；401/400 等不重试。
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _retry_delay(response, attempt):
    """优先遵守 Retry-After，否则按 0.5s、1s 退避，最多等 10s。"""
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return min(max(float(retry_after), 0.0), 10.0)
        except (TypeError, ValueError):
            pass
    return min(0.5 * (2 ** attempt), 4.0)


def _error_for_status(response):
    """把非 2xx 响应映射成对用户可读的 LLMError；2xx 返回 None。"""
    if response.status_code == 401:
        return LLMError("API Key 无效或已过期，请检查 .env 中的 LLM_API_KEY。", 502, "llm_auth")
    if response.status_code == 429:
        return LLMError("大模型请求过于频繁或额度不足，请稍后再试。", 429, "llm_rate_limit")
    if response.status_code >= 400:
        detail = response.text[:200]
        return LLMError(
            "大模型服务返回错误（HTTP {}）：{}".format(response.status_code, detail),
            502,
            "llm_http_error",
        )
    return None


class LLMError(Exception):
    """对外可展示的大模型调用异常。"""

    def __init__(self, message, status=502, code="llm_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class LLMClient:
    def __init__(self, api_key, base_url, model, timeout=90, max_tokens=4096, max_status_retries=2):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        # 仅对 429/5xx 做有限次数重试；超时和网络错误交给上层降级处理。
        self.max_status_retries = max_status_retries
        # 最近一次调用的 token 用量（接口返回 usage 时记录，用于费用/耗时证据）。
        self.last_usage = None

    @property
    def ready(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages, temperature=0.6, max_tokens=None, on_token=None):
        """调用 /chat/completions，返回纯文本内容。

        传入 on_token 时改用流式响应，每收到一段文本回调一次；否则走普通
        非流式请求，并对 429/5xx 做有限重试。
        """
        if not self.ready:
            raise LLMError("未配置 LLM_API_KEY，无法调用大模型。", 503, "llm_not_configured")
        if on_token is not None:
            return self.chat_stream(messages, temperature, max_tokens, on_token)

        self.last_usage = None
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.max_tokens,
        }
        headers = {
            "Authorization": "Bearer {}".format(self.api_key),
            "Content-Type": "application/json",
        }
        response = None
        for attempt in range(self.max_status_retries + 1):
            try:
                response = requests.post(
                    "{}/chat/completions".format(self.base_url),
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
            except requests.Timeout:
                # 超时通常意味着单次调用已经很长，再重试会进一步拉长等待。
                raise LLMError("大模型响应超时，请稍后重试或减少生成餐数。", 504, "llm_timeout")
            except requests.RequestException as exc:
                raise LLMError("无法连接大模型服务：{}".format(exc), 502, "llm_network_error")

            if (
                response.status_code in RETRYABLE_STATUS
                and attempt < self.max_status_retries
            ):
                time.sleep(_retry_delay(response, attempt))
                continue
            break

        error = _error_for_status(response)
        if error:
            raise error

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage")
            if isinstance(usage, dict):
                self.last_usage = {
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "total_tokens": usage.get("total_tokens"),
                }
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMError("大模型返回了无法解析的数据结构。", 502, "llm_bad_response")
        return content or ""

    def chat_stream(self, messages, temperature=0.6, max_tokens=None, on_token=None):
        """以 stream=True 调用 /chat/completions，边接收边回调，返回完整文本。

        流式请求不做 429/5xx 内部重试：一旦失败，由上层决定是否降级到
        非流式生成或演示引擎，避免用户长时间等待一个不可见的重试。
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "stream": True,
        }
        headers = {
            "Authorization": "Bearer {}".format(self.api_key),
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        try:
            response = requests.post(
                "{}/chat/completions".format(self.base_url),
                json=payload,
                headers=headers,
                timeout=self.timeout,
                stream=True,
            )
        except requests.Timeout:
            raise LLMError("大模型响应超时，请稍后重试或减少生成餐数。", 504, "llm_timeout")
        except requests.RequestException as exc:
            raise LLMError("无法连接大模型服务：{}".format(exc), 502, "llm_network_error")

        try:
            error = _error_for_status(response)
            if error:
                raise error

            parts = []
            try:
                # 不依赖 response.encoding（SSE 常被当成 ISO-8859-1），显式按 UTF-8 解码，
                # 否则中文食材名会变成乱码，进而被严格白名单误判为清单外食材。
                for raw_line in response.iter_lines(decode_unicode=False):
                    if not raw_line:
                        continue
                    if isinstance(raw_line, bytes):
                        line = raw_line.decode("utf-8", errors="replace")
                    else:
                        line = raw_line
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data_text = line[5:].strip()
                    if data_text == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_text)
                        delta = chunk["choices"][0].get("delta", {}).get("content") or ""
                    except (ValueError, KeyError, IndexError, TypeError):
                        continue
                    if delta:
                        parts.append(delta)
                        if on_token is not None:
                            on_token(delta)
            except requests.RequestException as exc:
                raise LLMError(
                    "流式响应中断：{}".format(exc), 502, "llm_stream_error"
                )
            return "".join(parts)
        finally:
            response.close()
