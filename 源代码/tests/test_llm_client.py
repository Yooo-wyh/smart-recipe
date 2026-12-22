"""大模型客户端的错误映射与瞬时故障重试测试。"""
import pytest
import requests

from backend.llm_client import LLMClient, LLMError


class FakeResponse:
    def __init__(self, status_code, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json = json_data
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self._json is None:
            raise ValueError("invalid json")
        return self._json


def _ok(content="hello"):
    return FakeResponse(200, {"choices": [{"message": {"content": content}}]})


def _client(**kwargs):
    return LLMClient("test-key", "https://example.test/v1", "test-model", **kwargs)


def test_chat_returns_content(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: _ok("hi"))
    assert _client().chat([{"role": "user", "content": "hi"}]) == "hi"


def test_retries_429_then_succeeds(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return FakeResponse(429, text="rate limited", headers={"Retry-After": "1"})
        return _ok("ok")

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert _client().chat([{"role": "user", "content": "hi"}]) == "ok"
    assert len(calls) == 2


def test_retries_5xx_then_succeeds(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return FakeResponse(503, text="unavailable")
        return _ok("ok")

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert _client().chat([{"role": "user", "content": "hi"}]) == "ok"
    assert len(calls) == 2


def test_429_exhausted_reports_rate_limit(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        return FakeResponse(429, text="rate limited")

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr("time.sleep", lambda _: None)
    with pytest.raises(LLMError) as exc:
        _client(max_status_retries=2).chat([{"role": "user", "content": "hi"}])
    assert exc.value.code == "llm_rate_limit"
    assert exc.value.status == 429
    assert len(calls) == 3


def test_auth_error_is_not_retried(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        return FakeResponse(401, text="unauthorized")

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(LLMError) as exc:
        _client().chat([{"role": "user", "content": "hi"}])
    assert exc.value.code == "llm_auth"
    assert len(calls) == 1


def test_timeout_is_not_retried(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        raise requests.Timeout("slow")

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(LLMError) as exc:
        _client().chat([{"role": "user", "content": "hi"}])
    assert exc.value.code == "llm_timeout"
    assert len(calls) == 1


def test_network_error_is_mapped(monkeypatch):
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(requests, "post", fake_post)
    with pytest.raises(LLMError) as exc:
        _client().chat([{"role": "user", "content": "hi"}])
    assert exc.value.code == "llm_network_error"


def test_malformed_success_response_is_mapped(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: FakeResponse(200, {}))
    with pytest.raises(LLMError) as exc:
        _client().chat([{"role": "user", "content": "hi"}])
    assert exc.value.code == "llm_bad_response"


class FakeStreamResponse:
    status_code = 200
    headers = {}
    text = ""

    def __init__(self):
        self.closed = False

    def iter_lines(self, decode_unicode=True):
        yield 'data: {"choices":[{"delta":{"content":"你"}}]}'
        yield 'data: {"choices":[{"delta":{"content":"好"}}]}'
        yield "data: [DONE]"

    def close(self):
        self.closed = True


def test_chat_stream_collects_tokens(monkeypatch):
    response = FakeStreamResponse()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response)
    tokens = []
    content = _client().chat_stream(
        [{"role": "user", "content": "hi"}], on_token=tokens.append
    )
    assert content == "你好"
    assert tokens == ["你", "好"]
    assert response.closed is True


def test_chat_delegates_to_stream_when_on_token_given(monkeypatch):
    response = FakeStreamResponse()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response)
    tokens = []
    content = _client().chat(
        [{"role": "user", "content": "hi"}], on_token=tokens.append
    )
    assert content == "你好"
    assert tokens == ["你", "好"]


class BrokenStreamResponse(FakeStreamResponse):
    def iter_lines(self, decode_unicode=False):
        yield 'data: {"choices":[{"delta":{"content":"你"}}]}'
        raise requests.exceptions.ChunkedEncodingError("broken")


def test_chat_stream_maps_interruption(monkeypatch):
    response = BrokenStreamResponse()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response)
    with pytest.raises(LLMError) as exc:
        _client().chat_stream(
            [{"role": "user", "content": "hi"}], on_token=lambda _: None
        )
    assert exc.value.code == "llm_stream_error"


class Utf8StreamResponse(FakeStreamResponse):
    def iter_lines(self, decode_unicode=False):
        yield 'data: {"choices":[{"delta":{"content":"燕麦片"}}]}'.encode("utf-8")
        yield b"data: [DONE]"


def test_chat_stream_decodes_utf8_tokens(monkeypatch):
    """SSE 行必须按 UTF-8 解码，不能被 response.encoding 的 ISO-8859-1 污染。"""
    response = Utf8StreamResponse()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response)
    tokens = []
    content = _client().chat_stream(
        [{"role": "user", "content": "hi"}], on_token=tokens.append
    )
    assert content == "燕麦片"
    assert tokens == ["燕麦片"]
