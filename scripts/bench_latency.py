"""모델/추론 설정별 응답 속도 측정 + 임베딩·이미지 입력 지원 확인."""

import io
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"].strip(),
    http_options=types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)),
)

SYS = "당신은 피싱 예방 교육용 시뮬레이터의 자녀 사칭 사기범 역할입니다. 메신저처럼 1~2문장으로 답하세요."
MSG = "누구세요? 우리 애 번호 아닌데"


def bench(model, level):
    cfg = types.GenerateContentConfig(system_instruction=SYS, max_output_tokens=300)
    if level:
        cfg.thinking_config = types.ThinkingConfig(thinking_level=level)
    t0 = time.time()
    first = None
    text = ""
    try:
        for chunk in client.models.generate_content_stream(model=model, contents=MSG, config=cfg):
            if chunk.text:
                first = first or time.time() - t0
                text += chunk.text
        print(f"{model:24s} {str(level):8s} 첫토큰 {first or 0:5.1f}s / 전체 {time.time()-t0:5.1f}s | {text.strip()[:40]!r}")
    except Exception as e:  # noqa: BLE001
        print(f"{model:24s} {str(level):8s} 실패: {str(e)[:90]}")


print("=== 속도 측정 (스트리밍) ===")
for m in ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]:
    for lv in [None, "MINIMAL"]:
        bench(m, lv)

print("\n=== 임베딩 모델 ===")
emb = [m.name for m in client.models.list() if "embedContent" in (getattr(m, "supported_actions", None) or [])]
print(emb)
for name in emb[:3]:
    try:
        t0 = time.time()
        r = client.models.embed_content(model=name, contents=["택배 주소지 불명 문자 링크"])
        print(f"[OK] {name} dim={len(r.embeddings[0].values)} {time.time()-t0:.1f}s")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {name} {str(e)[:90]}")

print("\n=== 이미지 입력 (VLM) ===")
img = Image.new("RGB", (600, 160), "white")
ImageDraw.Draw(img).text((10, 60), "[CJ] Delivery failed. Check address: http://bit.ly/x1", fill="black")
buf = io.BytesIO()
img.save(buf, format="PNG")
for m in ["gemini-3.6-flash", "gemini-3.5-flash-lite"]:
    try:
        t0 = time.time()
        r = client.models.generate_content(
            model=m,
            contents=[types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png"), "이미지 속 글자를 그대로 적어줘"],
            config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_level="MINIMAL")),
        )
        print(f"[OK] {m} {time.time()-t0:.1f}s -> {(r.text or '').strip()[:60]!r}")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {m} {str(e)[:90]}")
