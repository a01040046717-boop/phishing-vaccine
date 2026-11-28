"""Gemini 장애(503) 시 로컬 모델 자동 전환 테스트 — Gemini 호출을 강제로 실패시킨다."""

import os
os.environ.setdefault("PV_TEST", "1")  # 테스트 기록은 data/sessions_test 에 저장
import sys
import time
from pathlib import Path

os.environ["LLM_PROVIDER"] = "gemini"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.genai import errors  # noqa: E402

from core import config, llm  # noqa: E402
from core.schemas import MonitorResult  # noqa: E402


class _Down:
    def generate_content(self, **_):
        raise errors.APIError(503, {"error": {"message": "simulated outage"}})

    def generate_content_stream(self, **_):
        raise errors.APIError(503, {"error": {"message": "simulated outage"}})


class _Client:
    models = _Down()


llm._client = _Client()   # 모든 Gemini 호출이 503
config.LOCAL_FALLBACK = True

t0 = time.time()
print("generate:", llm.generate("scammer", "한 문장으로 인사해", max_tokens=40)[:60], f"({time.time() - t0:.1f}s)")
t0 = time.time()
r = llm.generate_structured("monitor", "사기범: 엄마 나야 폰 고장났어\n사용자: 누구세요?", MonitorResult)
print("structured: stage", r.stage, f"({time.time() - t0:.1f}s)")
t0 = time.time()
print("stream:", "".join(llm.stream("scammer", "짧게 자기소개", max_tokens=40))[:60], f"({time.time() - t0:.1f}s)")
print("\n호출 기록:")
for log in llm.usage.logs:
    print(f"  {log.role:8s} {log.model:22s} {'OK' if log.ok else 'FAIL ' + log.error[:40]}")

config.LOCAL_FALLBACK = False
try:
    llm.generate("scammer", "hi")
    print("[FAIL] 전환 OFF인데 성공함")
except llm.LLMUnavailable:
    print("[OK] LOCAL_FALLBACK=off 이면 전환하지 않고 오류 (실험 오염 방지)")
