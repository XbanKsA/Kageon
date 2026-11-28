"""OllamaClient against a fake Ollama server (httpx.MockTransport): what it sends and what it returns."""
import json

import httpx
import pytest

import llm
from llm import OllamaClient


@pytest.fixture
def ollama(monkeypatch):
    """Replaces the network with a fake Ollama. `sent` collects every /api/chat request body."""
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion", "tools", "thinking"]})
        body = json.loads(request.content)
        sent.append(body)
        if body.get("tools"):
            return httpx.Response(200, json={"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "open", "arguments": {"targets": ["spotify"]}}}]}})
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "Hello!"}})

    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return OllamaClient("http://ollama.test", "qwen3.5:9b"), sent


async def test_chat_tools_sends_tools_and_returns_the_whole_message(ollama):
    client, sent = ollama
    tools = [{"type": "function", "function": {"name": "open"}}]
    msg = await client.chat_tools([{"role": "user", "content": "open spotify"}], tools)
    assert sent[-1]["tools"] == tools and "format" not in sent[-1]
    assert msg["tool_calls"][0]["function"]["name"] == "open"


async def test_chat_still_returns_only_the_text(ollama):
    client, sent = ollama
    assert await client.chat([{"role": "user", "content": "hi"}]) == "Hello!"
    assert "tools" not in sent[-1]
    assert sent[-1]["think"] is False                 # sent because the model supports thinking


async def test_context_size_is_the_same_on_load_and_chat(ollama):
    client, sent = ollama
    client.num_ctx = 8192
    await client.warm("qwen3.5:9b")
    await client.chat_tools([{"role": "user", "content": "open spotify"}], [{"type": "function"}])
    assert [body["options"]["num_ctx"] for body in sent] == [8192, 8192]   # a different size would reload the model