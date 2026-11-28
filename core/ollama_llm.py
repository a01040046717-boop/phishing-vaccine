"""로컬 LLM 백엔드 (Ollama) — 외부 API 없이 PC 안에서 실행.

Ollama(https://ollama.com)는 내 컴퓨터에 LLM을 내려받아 localhost:11434 로 서비스한다.
인터넷·API 키 없이 동작하며, 대화 내용이 PC 밖으로 나가지 않는다.

llm.py 와 같은 인터페이스(generate / generate_structured / stream / embed)를 제공한다.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Iterator, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from core import config
from core.llm import CallLog, Image, LLMUnavailable, Turns, usage

T = TypeVar("T", bound=BaseModel)

_session = requests.Session()
_no_think: dict[str, bool] = {}   # 모델별 think=False 지원 여부 캐시
stats: list[dict] = []            # 호출별 입력/출력 토큰 수·처리 속도 (병목 분석용)


def _record(role: str, data: dict) -> None:
    pe, pd_ = data.get("prompt_eval_count", 0), data.get("prompt_eval_duration", 0) / 1e9
    ev, ed = data.get("eval_count", 0), data.get("eval_duration", 0) / 1e9
    stats.append({"role": role, "in_tok": pe, "in_s": round(pd_, 1), "out_tok": ev, "out_s": round(ed, 1),
                  "in_tps": round(pe / pd_, 1) if pd_ else None, "out_tps": round(ev / ed, 1) if ed else None})


def _messages(contents, system: str | None) -> list[dict]:
    msgs: list[dict] = []
    if system:
        msgs.append({"role": "system", "content": system})
    if isinstance(contents, Turns):
        for r, t in contents:
            msgs.append({"role": "assistant" if r == "model" else "user", "content": t})
    elif isinstance(contents, list):
        texts = [c for c in contents if isinstance(c, str)]
        images = [base64.b64encode(c.data).decode() for c in contents if isinstance(c, Image)]
        m = {"role": "user", "content": "\n\n".join(texts)}
        if images:
            m["images"] = images
        msgs.append(m)
    else:
        msgs.append({"role": "user", "content": str(contents)})
    return msgs


def _payload(model, messages, temperature, max_tokens, stream, fmt=None) -> dict:
    p = {
        "model": model,
        "messages": messages,
        "stream": stream,
        "keep_alive": "30m",
        "options": {"temperature": temperature, "num_ctx": config.OLLAMA_NUM_CTX,
                    "num_predict": max_tokens or -1},
    }
    if fmt is not None:
        p["format"] = fmt
    if _no_think.get(model, True):
        p["think"] = False      # 추론(thinking) 모델의 사고 과정을 꺼서 속도 확보
    return p


def _post(payload: dict, stream: bool) -> requests.Response:
    url = f"{config.OLLAMA_URL}/api/chat"
    try:
        r = _session.post(url, json=payload, stream=stream, timeout=config.OLLAMA_TIMEOUT)
    except requests.ConnectionError as e:
        raise LLMUnavailable("Ollama에 연결할 수 없습니다. Ollama가 실행 중인지 확인하세요 (ollama serve).") from e
    except requests.Timeout as e:
        raise LLMUnavailable(f"로컬 모델 응답 시간 초과 ({config.OLLAMA_TIMEOUT}s)") from e
    if r.status_code == 400 and "think" in r.text.lower() and payload.get("think") is False:
        _no_think[payload["model"]] = False        # 사고 끄기 미지원 모델 → 옵션 빼고 재시도
        payload = {k: v for k, v in payload.items() if k != "think"}
        return _post(payload, stream)
    if r.status_code == 404:
        raise LLMUnavailable(f"로컬 모델 '{payload['model']}'이 없습니다. 'ollama pull {payload['model']}'로 내려받으세요.")
    if r.status_code >= 400:
        raise LLMUnavailable(f"Ollama 오류 {r.status_code}: {r.text[:200]}")
    return r


def _model(role: str) -> str:
    """로컬 모드면 설정된 역할별 모델, Gemini 모드의 '장애 시 로컬 전환'이면 로컬 기본 모델."""
    if config.PROVIDER == "ollama":
        return config.MODELS[role][0]
    return config.OLLAMA_VISION_MODEL if role == "vision" else config.OLLAMA_MODEL


def _chat(role, contents, system, temperature, max_tokens, fmt=None) -> str:
    model = _model(role)
    t0 = time.time()
    try:
        r = _post(_payload(model, _messages(contents, system), temperature, max_tokens, False, fmt), False)
        data = r.json()
        _record(role, data)
        text = data.get("message", {}).get("content", "")
    except LLMUnavailable as e:
        usage.add(CallLog(role, model, time.time() - t0, False, str(e)[:120]))
        raise
    usage.add(CallLog(role, model, time.time() - t0, True))
    return text.strip()


def generate(role, contents, *, system=None, temperature=0.7, max_tokens=None) -> str:
    text = _chat(role, contents, system, temperature, max_tokens)
    if not text:
        raise LLMUnavailable("로컬 모델이 빈 응답을 반환했습니다.")
    return text


def generate_structured(role, contents, schema: type[T], *, system=None, temperature=0.0) -> T:
    """JSON 스키마로 출력을 강제(Ollama structured outputs)하고 Pydantic으로 검증. 실패 시 오류를 알려주고 1회 재시도."""
    js = schema.model_json_schema()
    guide = ("\n\n[출력 형식] 반드시 주어진 JSON 스키마에 맞는 JSON 객체 하나만 출력하세요. 설명 문장 금지.\n"
             f"스키마: {json.dumps(js, ensure_ascii=False)[:3000]}")
    sys_prompt = (system or "") + guide
    last = ""
    for _ in range(2):
        extra = contents
        if last:
            extra = (contents if isinstance(contents, str) else str(contents)) + \
                f"\n\n[이전 출력 오류 — 스키마에 맞게 다시 출력]\n{last[:500]}"
        text = _chat(role, extra, sys_prompt, temperature, None, fmt=js)
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            last = str(e)
    raise LLMUnavailable(f"로컬 모델 구조화 출력 검증 실패: {last[:150]}")


def stream(role, contents, *, system=None, temperature=0.9, max_tokens=400) -> Iterator[str]:
    model = _model(role)
    t0 = time.time()
    r = _post(_payload(model, _messages(contents, system), temperature, max_tokens, True), True)
    got = False
    for line in r.iter_lines():
        if not line:
            continue
        data = json.loads(line)
        piece = data.get("message", {}).get("content", "")
        if piece:
            got = True
            yield piece
        if data.get("done"):
            _record(role, data)
            break
    usage.add(CallLog(role, model, time.time() - t0, got))
    if not got:
        raise LLMUnavailable("로컬 모델이 빈 응답을 반환했습니다.")


def embed(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    model = config.OLLAMA_EMBED_MODEL
    out: list[list[float]] = []
    for i in range(0, len(texts), 16):
        t0 = time.time()
        try:
            r = _session.post(f"{config.OLLAMA_URL}/api/embed", json={"model": model, "input": texts[i : i + 16]},
                              timeout=config.OLLAMA_TIMEOUT)
        except requests.ConnectionError as e:
            raise LLMUnavailable("Ollama에 연결할 수 없습니다.") from e
        if r.status_code >= 400:
            raise LLMUnavailable(f"임베딩 오류 {r.status_code}: {r.text[:150]} (ollama pull {model})")
        out.extend(r.json()["embeddings"])
        usage.add(CallLog("embed", model, time.time() - t0, True))
    return out


def warmup() -> float:
    """모델을 미리 메모리에 올려 첫 응답 지연(콜드 스타트)을 없앤다. 반환: 걸린 시간(초)."""
    t0 = time.time()
    models = {config.OLLAMA_MODEL, config.OLLAMA_VISION_MODEL}
    for m in models:
        try:  # 빈 messages 요청 = 모델 로드만 수행.
            # 실제 요청과 같은 num_ctx 로 올려야 첫 요청에서 모델을 다시 불러오지 않는다 (재로딩 ~25s)
            _session.post(f"{config.OLLAMA_URL}/api/chat",
                          json={"model": m, "messages": [], "keep_alive": "30m",
                                "options": {"num_ctx": config.OLLAMA_NUM_CTX}},
                          timeout=config.OLLAMA_TIMEOUT)
        except Exception:  # noqa: BLE001
            pass
    try:
        _session.post(f"{config.OLLAMA_URL}/api/embed",
                      json={"model": config.OLLAMA_EMBED_MODEL, "input": ["warmup"], "keep_alive": "30m"},
                      timeout=config.OLLAMA_TIMEOUT)
    except Exception:  # noqa: BLE001
        pass
    return time.time() - t0


_avail: dict = {"t": 0.0, "ok": False}


def available() -> bool:
    """Gemini 장애 시 로컬 전환이 가능한지 (60초 캐시)."""
    if time.time() - _avail["t"] > 60:
        s = status()
        _avail.update(t=time.time(), ok=s["running"] and not s["missing"])
    return _avail["ok"]


def status() -> dict:
    """Ollama 실행 여부와 설치된 모델 목록 (UI 표시용)."""
    try:
        r = _session.get(f"{config.OLLAMA_URL}/api/tags", timeout=3)
        names = [m["name"] for m in r.json().get("models", [])]
        need = {config.OLLAMA_MODEL, config.OLLAMA_VISION_MODEL, config.OLLAMA_EMBED_MODEL}
        missing = [n for n in need if not any(x == n or x.startswith(n + ":") or x.split(":")[0] == n for x in names)]
        return {"running": True, "models": names, "missing": missing}
    except Exception:  # noqa: BLE001
        return {"running": False, "models": [], "missing": []}
