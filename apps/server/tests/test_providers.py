import io
import json
import wave

import httpx
import pytest

from companion.config import Settings
from companion.providers import ProviderNotFoundError, get, list_providers, registry
from companion.providers.base import (
    ASRProvider,
    EmbeddingProvider,
    LLMProvider,
    ProviderRequires,
    TTSProvider,
)
from companion.providers.embedding.hash import HashEmbedding
from companion.providers.embedding.openai_compat import OpenAICompatEmbedding
from companion.providers.health import check_all
from companion.providers.llm.openai_compat import OpenAICompatLLM
from companion.vectorstore.numpy_store import NumpyVectorStore, encode_vec


def make_settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


# ---------- registry ----------


def test_registry_builtin_names():
    names = {k: {p.name for p in list_providers(k)} for k in ("llm", "embedding", "tts", "asr")}
    assert {"echo", "openai_compat"} <= names["llm"]
    assert {"hash", "openai_compat"} <= names["embedding"]
    assert "stub" in names["tts"]
    assert "stub" in names["asr"]


def test_registry_unknown_name_raises_with_hint():
    with pytest.raises(ProviderNotFoundError) as ei:
        get("llm", "nope", make_settings())
    assert "echo" in str(ei.value)


def test_registry_default_from_settings_and_protocols():
    s = make_settings()
    assert isinstance(get("llm", None, s), LLMProvider)
    assert isinstance(get("embedding", None, s), EmbeddingProvider)
    assert isinstance(get("tts", None, s), TTSProvider)
    assert isinstance(get("asr", None, s), ASRProvider)


def test_requires_declared():
    by_name = {p.name: p.requires for p in list_providers("llm")}
    assert by_name["echo"].network is False
    assert by_name["openai_compat"].network is True
    for kind in ("tts", "asr"):
        for info in list_providers(kind):
            if info.name == "stub":
                assert not info.requires.gpu and not info.requires.network


# ---------- echo / stubs ----------


async def test_echo_chat_and_stream():
    llm = get("llm", "echo", make_settings())
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "你好呀"},
    ]
    text = await llm.chat(msgs)
    assert "你好呀" in text
    chunks = [c async for c in llm.stream(msgs)]
    assert "".join(chunks) == text
    assert len(chunks) == len(text)
    assert (await llm.health()).ok


async def test_echo_without_user_message():
    assert await get("llm", "echo", make_settings()).chat([])


async def test_tts_stub_valid_wav_and_duration_scales():
    tts = get("tts", "stub", make_settings())

    def duration(data: bytes) -> float:
        with wave.open(io.BytesIO(data)) as w:
            assert w.getnchannels() == 1
            assert w.getsampwidth() == 2
            return w.getnframes() / w.getframerate()

    short = duration(await tts.synthesize("嗯"))
    long = duration(await tts.synthesize("今天天气很好，我们出去走走吧。" * 3))
    assert short > 0
    assert long > short
    assert duration(await tts.synthesize("")) > 0
    assert (await tts.health()).ok


async def test_asr_stub():
    asr = get("asr", "stub", make_settings())
    result = await asr.transcribe(b"\x00" * 100)
    assert result.text
    assert result.events == []
    assert (await asr.health()).ok


# ---------- hash embedding ----------


async def test_hash_embedding_deterministic_and_normalized():
    emb = HashEmbedding()
    a1, a2 = await emb.embed(["我小时候在乡下长大", "我小时候在乡下长大"])
    assert a1 == a2
    assert len(a1) == emb.dim == 256
    assert abs(sum(x * x for x in a1) - 1.0) < 1e-6
    assert await emb.embed([""]) == [[0.0] * 256]


async def test_hash_embedding_similar_text_ranks_higher():
    emb = HashEmbedding()
    docs = ["小时候在乡下种地", "昨天去超市买了苹果", "今天吃什么饭"]
    vecs = await emb.embed(docs)
    (q,) = await emb.embed(["你小时候在乡下做什么"])
    cands = [(str(i), encode_vec(v)) for i, v in enumerate(vecs)]
    top = NumpyVectorStore().search(q, cands, k=1)
    assert top[0][0] == "0"


# ---------- openai_compat health ----------


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def json_response(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, json=body)


CHAT_OK = {
    "id": "x",
    "object": "chat.completion",
    "created": 0,
    "model": "m",
    "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "pong"}}
    ],
}
ERR = {"error": {"message": "x", "type": "e"}}
HI = [{"role": "user", "content": "hi"}]


def llm(handler=None, **kw) -> OpenAICompatLLM:
    base = {"llm_base_url": "https://api.example.com/v1", "llm_api_key": "k", "llm_model": "m"}
    base.update(kw)
    client = client_for(handler) if handler else None
    return OpenAICompatLLM(make_settings(**base), http_client=client)


async def test_llm_health_ok():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return json_response(200, CHAT_OK)

    h = await llm(handler).health()
    assert h.ok and h.latency_ms is not None
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["model"] == "m"


async def test_llm_health_missing_key():
    h = await llm(llm_api_key="").health()
    assert not h.ok and "API Key" in h.detail


async def test_llm_health_missing_base_url_and_model():
    assert "接口地址" in (await llm(llm_base_url="").health()).detail
    assert "模型" in (await llm(llm_model="").health()).detail


async def test_llm_local_without_key_allowed():
    h = await llm(
        lambda r: json_response(200, CHAT_OK),
        llm_base_url="http://localhost:11434/v1",
        llm_api_key="",
    ).health()
    assert h.ok


async def test_llm_health_401():
    h = await llm(lambda r: json_response(401, ERR)).health()
    assert not h.ok and "401" in h.detail and "Key" in h.detail


async def test_llm_health_404_model():
    h = await llm(lambda r: json_response(404, ERR), llm_model="bad-model").health()
    assert not h.ok and "bad-model" in h.detail and "404" in h.detail


async def test_llm_health_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns fail", request=request)

    h = await llm(handler).health()
    assert not h.ok and "api.example.com" in h.detail and "无法连接" in h.detail


async def test_llm_health_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    h = await llm(handler).health()
    assert not h.ok and "超时" in h.detail


async def test_llm_chat_returns_text_and_error_is_actionable():
    assert await llm(lambda r: json_response(200, CHAT_OK)).chat(HI) == "pong"
    with pytest.raises(RuntimeError, match="401"):
        await llm(lambda r: json_response(401, ERR)).chat(HI)


async def test_llm_stream_parses_sse():
    lines = []
    for piece in ["你", "好"]:
        chunk = {
            "id": "x",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": "m",
            "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
        }
        lines.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n")
    lines.append("data: [DONE]\n\n")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content="".join(lines).encode(), headers={"content-type": "text/event-stream"}
        )

    out = [c async for c in llm(handler).stream(HI)]
    assert "".join(out) == "你好"


async def test_embedding_openai_compat():
    def handler(request: httpx.Request) -> httpx.Response:
        n = len(json.loads(request.content)["input"])
        data = [{"object": "embedding", "index": i, "embedding": [0.1, 0.2, 0.3]} for i in range(n)]
        usage = {"prompt_tokens": 1, "total_tokens": 1}
        return json_response(200, {"object": "list", "model": "m", "data": data, "usage": usage})

    s = make_settings(llm_base_url="https://api.example.com/v1", llm_api_key="k")
    emb = OpenAICompatEmbedding(s, http_client=client_for(handler))
    vecs = await emb.embed(["a", "b"])
    assert len(vecs) == 2 and emb.dim == 3
    assert (await emb.health()).ok


async def test_embedding_health_failures():
    s = make_settings(llm_base_url="https://api.example.com/v1", llm_api_key="")
    assert "API Key" in (await OpenAICompatEmbedding(s).health()).detail
    s2 = make_settings(llm_base_url="https://api.example.com/v1", llm_api_key="k")
    emb = OpenAICompatEmbedding(s2, http_client=client_for(lambda r: json_response(401, ERR)))
    assert "401" in (await emb.health()).detail


# ---------- check_all ----------


async def test_check_all_defaults():
    result = await check_all(make_settings())
    assert set(result) == {"llm", "embedding", "tts", "asr"}
    for item in result.values():
        assert item["ok"] is True
        assert set(item) == {"name", "ok", "detail", "latency_ms", "requires"}
        assert item["requires"]["network"] is False


async def test_check_all_isolates_failures():
    result = await check_all(make_settings(llm_provider="no_such", tts_provider="stub"))
    assert result["llm"]["ok"] is False and "no_such" in result["llm"]["detail"]
    assert result["tts"]["ok"] is True


async def test_check_all_catches_provider_exception(monkeypatch):
    class Boom:
        name = "boom"
        requires = ProviderRequires(False, False)

        async def health(self):
            raise ValueError("kaboom")

    monkeypatch.setitem(registry._factories["asr"], "boom", lambda s: Boom())
    result = await check_all(make_settings(asr_provider="boom"))
    assert result["asr"]["ok"] is False
    assert "kaboom" in result["asr"]["detail"]
