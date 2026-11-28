"""전역 설정: 경로, 에이전트별 모델 라우팅."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()


def refresh_api_key() -> str:
    """배포(Streamlit Community Cloud)에서는 .env 대신 앱 설정의 Secrets에 키를 넣는다.
    실행 중에 Secrets를 저장해도 앱을 재시작하지 않고 다음 접속부터 바로 반영되도록 매번 다시 읽는다."""
    global API_KEY
    try:
        import streamlit as _st
        key = str(_st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:  # noqa: BLE001  (secrets 파일이 없는 로컬·스크립트 실행)
        key = ""
    if key:
        API_KEY = key
    return API_KEY


if not API_KEY:
    refresh_api_key()

DATA_DIR = ROOT / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
# 테스트·벤치마크 스크립트는 PV_TEST=1 로 실행해 사용자 훈련 기록과 섞이지 않게 한다
SESSIONS_DIR = (Path(os.environ["PV_SESSIONS_DIR"]) if os.getenv("PV_SESSIONS_DIR")
                else DATA_DIR / ("sessions_test" if os.getenv("PV_TEST") == "1" else "sessions"))
CACHE_DIR = DATA_DIR / "cache"
EVAL_DIR = DATA_DIR / "eval"
for _d in (SESSIONS_DIR, CACHE_DIR, EVAL_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 에이전트별 모델 (앞에서부터 시도, 429/5xx 시 다음 모델로 자동 전환)
# 무료 티어 한도는 '모델별'로 따로 잡히므로 역할마다 기본 모델을 분산 배치한다.
# 2026-11-24 측정 (scripts/bench_latency.py):
#   3.5-flash-lite ~0.7s | 3.1-flash-lite(MINIMAL) ~1.1s | 3.5-flash ~7s | 3.6-flash ~16s(503 잦음)
# ---------------------------------------------------------------------------
MODELS: dict[str, list[str]] = {
    "scammer": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    # 3.1-flash-lite는 2026-11-24 오후 504/503 빈발 → 3.5-flash-lite 우선
    "monitor": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    # 3.5-flash는 혼잡 시 40s+·504 → 리포트 대기시간 단축을 위해 flash-lite 우선 (품질 차이 미미)
    "evaluator": ["gemini-3.5-flash-lite", "gemini-3.5-flash"],
    "vision": ["gemini-3.5-flash-lite", "gemini-3.5-flash"],
    "simulator": ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"],
}
# 환경변수로 개별 덮어쓰기 가능: MODEL_SCAMMER=gemini-3.5-flash 등
for _role in MODELS:
    _override = os.getenv(f"MODEL_{_role.upper()}", "").strip()
    if _override:
        MODELS[_role] = [_override] + [m for m in MODELS[_role] if m != _override]

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768

# ---------------------------------------------------------------------------
# 제공자 선택: gemini(기본, 무료 API) | ollama(로컬 모델 — 외부 API 없이 PC에서 실행)
# ---------------------------------------------------------------------------
PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e2b-it-qat").strip()        # 대화·판정·평가 (4.3GB, 이미지 지원)
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", OLLAMA_MODEL).strip()  # 이미지 분석
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3").strip()        # RAG 임베딩
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "600"))                     # 초 (CPU 실행은 느림)

# Gemini 모드에서 모든 Gemini 모델이 실패(429/5xx/네트워크)하면 로컬 모델로 자동 전환 (Ollama 실행 중일 때만)
LOCAL_FALLBACK = os.getenv("LOCAL_FALLBACK", "on").strip().lower() in ("on", "1", "true", "yes")

# 특정 역할만 로컬 모델로 돌리기 (예: LOCAL_ROLES=simulator → 실험용 사용자 AI는 로컬, 나머지는 Gemini)
# 실험에서 Gemini 무료 한도를 아끼고, 평가 대상(사기범·감시)과 데이터 생성 모델을 분리하는 용도
LOCAL_ROLES = {r.strip() for r in os.getenv("LOCAL_ROLES", "").split(",") if r.strip()}

if PROVIDER == "ollama":
    MODELS = {role: [OLLAMA_MODEL] for role in MODELS}
    MODELS["vision"] = [OLLAMA_VISION_MODEL]
    EMBED_MODEL = OLLAMA_EMBED_MODEL.replace(":", "_")   # 임베딩 캐시 파일 이름 구분용
    EMBED_DIM = 0                                        # 로컬 임베딩은 모델 기본 차원 사용

# 훈련 진행
MAX_TURNS = 12              # 사용자 발화 기준 최대 턴
REFUSALS_TO_GIVE_UP = 2     # 연속 거부/종료 횟수가 이만큼이면 사기범이 포기 → 방어 성공
