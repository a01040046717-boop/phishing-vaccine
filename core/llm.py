"""LLM 호출 래퍼 — 제공자(provider) 교체 가능.

- LLM_PROVIDER=gemini (기본): Google Gemini API
- LLM_PROVIDER=ollama       : PC에서 직접 돌리는 로컬 모델 (외부 API 없음) → core/ollama_llm.py
에이전트 코드는 이 모듈의 generate / generate_structured / stream / embed 만 쓰므로 제공자와 무관하다.

- 역할(role)별 모델 라우팅 + 429/5xx/타임아웃 시 다음 모델로 자동 전환(fallback)
- 구조화 출력(Pydantic 스키마) / 스트리밍 / 이미지 입력 / 임베딩
- 호출별 지연시간·모델 기록 (UI 표시 및 보고서용)
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Iterator, Sequence, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from core import config

T = TypeVar("T", bound=BaseModel)

RETRYABLE = {408, 429, 500, 502, 503, 504}

# 역할극/사기 사례 분석이 과도하게 차단되지 않도록 'HIGH만 차단'
SAFETY = [
    types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.BLOCK_ONLY_HIGH)
    for c in (
        types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
        types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
    )
]


class LLMUnavailable(RuntimeError):
    """모든 후보 모델이 실패했을 때."""


@dataclass
class CallLog:
    role: str
    model: str
    seconds: float
    ok: bool
    error: str = ""


@dataclass
class UsageTracker:
    logs: list[CallLog] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, log: CallLog) -> None:
        with self._lock:
            self.logs.append(log)

    def last(self, role: str) -> CallLog | None:
        with self._lock:
            for log in reversed(self.logs):
                if log.role == role and log.ok:
                    return log
        return None


usage = UsageTracker()


# ---------------------------------------------------------------- 제공자 공통 입력 형식
@dataclass
class Image:
    data: bytes
    mime: str


class Turns(list):
    """[(role, text)] 대화 기록. role은 'user' 또는 'model'."""


def _ollama(role: str | None = None) -> bool:
    return config.PROVIDER == "ollama" or (role is not None and role in config.LOCAL_ROLES)


def _g(contents):
    """공통 형식 → Gemini SDK 형식."""
    if isinstance(contents, Turns):
        return [types.Content(role=r, parts=[types.Part.from_text(text=t)]) for r, t in contents]
    if isinstance(contents, list):
        return [types.Part.from_bytes(data=c.data, mime_type=c.mime) if isinstance(c, Image) else c
                for c in contents]
    return contents


_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        if not config.API_KEY:
            raise LLMUnavailable(".env 파일에 GEMINI_API_KEY가 없습니다.")
        _client = genai.Client(
            api_key=config.API_KEY,
            # SDK 자체 재시도는 끄고(한도 초과 시 수 시간 대기하는 문제) 모델 전환으로 대응
            http_options=types.HttpOptions(
                timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )
    return _client


def _config(
    system: str | None,
    temperature: float,
    schema: type[BaseModel] | None,
    thinking: str | None,
    max_tokens: int | None,
) -> types.GenerateContentConfig:
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        safety_settings=SAFETY,
        max_output_tokens=max_tokens,
    )
    if schema is not None:
        cfg.response_mime_type = "application/json"
        cfg.response_schema = schema
    if thinking:
        cfg.thinking_config = types.ThinkingConfig(thinking_level=thinking)
    return cfg


def _is_retryable(e: Exception) -> bool:
    if isinstance(e, errors.APIError):
        return e.code in RETRYABLE
    # 네트워크 계층 오류(타임아웃·연결 끊김·프로토콜 오류)는 전송 라이브러리 모듈로 판별
    if isinstance(e, (TimeoutError, ConnectionError, OSError)):
        return True
    module = type(e).__module__ or ""
    return module.startswith(("httpx", "httpcore", "requests", "urllib3", "aiohttp", "ssl", "h11", "h2"))


def _short(e: Exception) -> str:
    return str(e).split("{")[0].strip()[:120]


def _run(role: str, fn, models: Sequence[str] | None = None):
    """후보 모델을 순서대로 시도한다. fn(model, use_thinking) -> result"""
    candidates = list(models or config.MODELS[role])
    last_err: Exception | None = None
    for model in candidates:
        use_thinking = True
        for _ in range(2):  # thinking 미지원 400이면 thinking 없이 1회 재시도
            t0 = time.time()
            try:
                result = fn(model, use_thinking)
                usage.add(CallLog(role, model, time.time() - t0, True))
                return result
            except Exception as e:  # noqa: BLE001
                usage.add(CallLog(role, model, time.time() - t0, False, _short(e)))
                last_err = e
                if (
                    isinstance(e, errors.APIError)
                    and e.code == 400
                    and "thinking" in str(e).lower()
                    and use_thinking
                ):
                    use_thinking = False
                    continue
                if _is_retryable(e):
                    break  # 다음 모델
                raise
    raise LLMUnavailable(f"모든 모델 호출 실패 ({', '.join(candidates)}): {_short(last_err)}")


def generate(
    role: str,
    contents,
    *,
    system: str | None = None,
    temperature: float = 0.7,
    thinking: str | None = "MINIMAL",
    max_tokens: int | None = None,
) -> str:
    if _ollama(role):
        from core import ollama_llm
        return ollama_llm.generate(role, contents, system=system, temperature=temperature, max_tokens=max_tokens)

    def call(model, use_thinking):
        r = client().models.generate_content(
            model=model,
            contents=_g(contents),
            config=_config(system, temperature, None, thinking if use_thinking else None, max_tokens),
        )
        if not r.text:
            fr = r.candidates[0].finish_reason if r.candidates else r.prompt_feedback
            raise errors.APIError(503, {"error": {"message": f"empty response: {fr}"}})
        return r.text.strip()

    try:
        return _run(role, call)
    except LLMUnavailable:
        if not _local_fallback_ok():
            raise
        from core import ollama_llm
        return ollama_llm.generate(role, contents, system=system, temperature=temperature, max_tokens=max_tokens)


def generate_structured(
    role: str,
    contents,
    schema: type[T],
    *,
    system: str | None = None,
    temperature: float = 0.0,
    thinking: str | None = "MINIMAL",
) -> T:
    if _ollama(role):
        from core import ollama_llm
        return ollama_llm.generate_structured(role, contents, schema, system=system, temperature=temperature)

    def call(model, use_thinking):
        r = client().models.generate_content(
            model=model,
            contents=_g(contents),
            config=_config(system, temperature, schema, thinking if use_thinking else None, None),
        )
        if isinstance(r.parsed, schema):
            return r.parsed
        if r.text:
            return schema.model_validate_json(r.text)
        raise errors.APIError(503, {"error": {"message": "empty structured response"}})

    try:
        return _run(role, call)
    except LLMUnavailable:
        if not _local_fallback_ok():
            raise
        from core import ollama_llm
        return ollama_llm.generate_structured(role, contents, schema, system=system, temperature=temperature)


def stream(
    role: str,
    contents,
    *,
    system: str | None = None,
    temperature: float = 0.9,
    thinking: str | None = "MINIMAL",
    max_tokens: int | None = 400,
) -> Iterator[str]:
    """텍스트 조각을 순서대로 내보낸다. 첫 조각이 나오기 전 실패하면 다음 모델로, 모두 실패하면 로컬 모델로 전환."""
    if _ollama(role):
        from core import ollama_llm
        yield from ollama_llm.stream(role, contents, system=system, temperature=temperature, max_tokens=max_tokens)
        return
    try:
        # _gemini_stream 은 첫 조각 전에 모두 실패할 때만 LLMUnavailable 을 던진다 → 중복 출력 없이 전환 가능
        yield from _gemini_stream(role, contents, system, temperature, thinking, max_tokens)
    except LLMUnavailable:
        if not _local_fallback_ok():
            raise
        from core import ollama_llm
        yield from ollama_llm.stream(role, contents, system=system, temperature=temperature, max_tokens=max_tokens)


def _local_fallback_ok() -> bool:
    if not config.LOCAL_FALLBACK:
        return False
    from core import ollama_llm
    return ollama_llm.available()


def _gemini_stream(role, contents, system, temperature, thinking, max_tokens) -> Iterator[str]:
    contents = _g(contents)
    candidates = config.MODELS[role]
    last_err: Exception | None = None
    for model in candidates:
        t0 = time.time()
        started = False
        try:
            cfg = _config(system, temperature, None, thinking, max_tokens)
            for chunk in client().models.generate_content_stream(model=model, contents=contents, config=cfg):
                if chunk.text:
                    started = True
                    yield chunk.text
            if not started:
                raise errors.APIError(503, {"error": {"message": "empty stream"}})
            usage.add(CallLog(role, model, time.time() - t0, True))
            return
        except Exception as e:  # noqa: BLE001
            usage.add(CallLog(role, model, time.time() - t0, False, _short(e)))
            last_err = e
            if started:
                return  # 스트리밍 도중 끊김: 이미 받은 부분까지만 사용 (채팅 흐름 유지)
            if not (_is_retryable(e) or isinstance(e, errors.APIError)):
                raise
    raise LLMUnavailable(f"모든 모델 호출 실패: {_short(last_err)}")


def image_part(data: bytes, mime_type: str) -> Image:
    return Image(data, mime_type)


def embed(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    # 임베딩은 문서 벡터와 같은 공간이어야 하므로 역할별 전환(LOCAL_ROLES)을 적용하지 않는다
    if _ollama():
        from core import ollama_llm
        return ollama_llm.embed(texts, task_type)
    out: list[list[float]] = []
    for i in range(0, len(texts), 20):
        batch = texts[i : i + 20]
        t0 = time.time()
        r = client().models.embed_content(
            model=config.EMBED_MODEL,
            contents=batch,
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=config.EMBED_DIM),
        )
        usage.add(CallLog("embed", config.EMBED_MODEL, time.time() - t0, True))
        out.extend(e.values for e in r.embeddings)
    return out


def to_contents(turns: list[tuple[str, str]]) -> Turns:
    """[(role, text)] -> 제공자 공통 대화 기록. role은 'user' 또는 'model'."""
    return Turns(turns)
