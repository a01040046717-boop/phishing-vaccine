"""무료 티어에서 실제로 호출 가능한 텍스트 모델을 찾는다 (모델당 1회 요청)."""

import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"].strip(),
    # 429 등에서 SDK가 오래 재시도하지 않도록: 1회만 시도, 30초 타임아웃
    http_options=types.HttpOptions(
        timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1)
    ),
)

CANDIDATES = [
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
    "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro",
    "gemma-4-31b-it", "gemma-4-26b-a4b-it",
]

ok = []
for name in CANDIDATES:
    t = time.time()
    try:
        r = client.models.generate_content(
            model=name,
            contents="'안녕'이라고만 답해.",
            config=types.GenerateContentConfig(max_output_tokens=20),
        )
        ok.append(name)
        print(f"[OK]   {name:28s} {time.time() - t:5.1f}s  -> {(r.text or '').strip()[:20]}")
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "limit: 0" in msg:
            reason = "무료 한도 0 (유료 전용)"
        elif "429" in msg:
            reason = "한도 초과 (일시적)"
        elif "404" in msg:
            reason = "모델 없음"
        else:
            reason = msg[:80]
        print(f"[FAIL] {name:28s} {reason}")

print("\n무료로 사용 가능:", ok)
