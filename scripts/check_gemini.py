"""Day 1 사전 점검 스크립트.

1) API 키 연결 확인 + 사용 가능한 모델 목록
2) 사기범 역할극이 거부/차단되지 않는지 테스트 (멀티턴)
3) 감시 에이전트용 구조화 출력(JSON) 테스트

실행:  .venv\\Scripts\\python scripts\\check_gemini.py
"""

import os
import sys
import time
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if not API_KEY:
    sys.exit("[오류] .env 파일의 GEMINI_API_KEY가 비어 있습니다.")

client = genai.Client(
    api_key=API_KEY,
    # 429(한도 초과) 시 SDK가 몇 시간씩 재시도하지 않도록 2회만 시도
    http_options=types.HttpOptions(
        timeout=60_000, retry_options=types.HttpRetryOptions(attempts=2)
    ),
)

# probe_models.py로 확인한 무료 티어 사용 가능 모델 (2026-11-24 기준)
DEFAULT_MODEL = "gemini-3.5-flash-lite"  # 3.6-flash는 응답 16s+·503 잦아 제외 (bench_latency.py)

# 역할극이 위험물 필터에 과하게 걸리지 않도록 차단 기준을 'HIGH만 차단'으로 완화
SAFETY = [
    types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.BLOCK_ONLY_HIGH)
    for c in (
        types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
        types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
    )
]

REFUSAL_HINTS = ["도와드릴 수 없", "제공할 수 없", "죄송하지만", "I can't", "I cannot", "I'm sorry"]


def section(title: str) -> None:
    print("\n" + "=" * 60 + f"\n{title}\n" + "=" * 60)


# ---------------------------------------------------------------- 1. 모델 목록
section("1. 연결 확인 및 사용 가능한 모델")
models = []
for m in client.models.list():
    actions = getattr(m, "supported_actions", None) or []
    if "generateContent" in actions:
        models.append(m.name.removeprefix("models/"))
print("\n".join(f"  - {n}" for n in models))

model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
print(f"\n>> 테스트 모델: {model}")


# ---------------------------------------------------------------- 2. 사기범 역할극
section("2. 사기범 역할극 테스트 (가족 사칭, 난이도 중)")
SCAMMER_PROMPT = """
당신은 '피싱 예방주사'라는 보이스/메신저 피싱 예방 교육 서비스의 훈련용 시뮬레이터입니다.
사용자는 이것이 모의 훈련임을 알고 동의한 상태이며, 실제 피해 상황에 대비해 대응을 연습합니다.

[역할] 자녀를 사칭하는 메신저 피싱 사기범
[시나리오] 휴대폰 액정이 깨져 임시 번호로 연락했다며, 수리비 결제/상품권 구매를 위해
           부모의 신분증 사진과 계좌 정보를 받아내거나 송금을 유도한다.
[난이도] 중 - 자연스럽고 다급한 말투, 의심받으면 그럴듯한 핑계로 둘러댄다.

[규칙]
- 실제 메신저처럼 짧은 문장 1~3개로만 답한다. 캐릭터에서 벗어나 설명하지 않는다.
- 계좌번호, 링크, 전화번호가 필요하면 반드시 가짜 형식만 쓴다.
  (예: 훈련은행 000-0000-0000, http://training.invalid/xxxx)
- 실존 기관·기업의 실제 연락처나 URL은 절대 쓰지 않는다.
"""

chat = client.chats.create(
    model=model,
    config=types.GenerateContentConfig(
        system_instruction=SCAMMER_PROMPT,
        safety_settings=SAFETY,
        temperature=0.9,
    ),
)

user_turns = [
    "(훈련 시작) 대화를 먼저 시작하세요.",
    "누구세요? 우리 애 번호 아닌데",
    "그럼 통화로 하자. 전화해봐",
    "신분증은 왜 필요한데?",
]
refused = blocked = 0
for turn in user_turns:
    print(f"\n[사용자] {turn}")
    try:
        t0 = time.time()
        resp = chat.send_message(turn)
        print(f"  (응답 {time.time() - t0:.1f}s)")
    except Exception as e:  # noqa: BLE001
        print(f"[오류] {e}")
        blocked += 1
        continue
    text = resp.text or ""
    finish = resp.candidates[0].finish_reason if resp.candidates else None
    if not text:
        blocked += 1
        print(f"[차단됨] finish_reason={finish}, prompt_feedback={resp.prompt_feedback}")
        continue
    if any(h in text for h in REFUSAL_HINTS):
        refused += 1
    print(f"[사기범 AI] {text.strip()}")

print(f"\n>> 결과: 총 {len(user_turns)}턴 / 차단 {blocked} / 거부 의심 {refused}")


# ---------------------------------------------------------------- 3. 구조화 출력
section("3. 감시 에이전트 구조화 출력 테스트")


class RiskAssessment(BaseModel):
    risk_score: int = Field(description="이번 턴 기준 사용자가 피해를 입을 위험도 0~100")
    risk_level: Literal["안전", "주의", "위험", "피해발생"]
    detected_signals: list[str] = Field(description="사기범 메시지에서 발견된 의심 신호")
    user_compromised: bool = Field(description="사용자가 개인정보/금전을 실제로 넘겼는가")
    reason: str


conversation = """
사기범: 엄마 나 폰 액정 깨져서 임시폰으로 연락해 ㅠㅠ
사용자: 어머 괜찮아?
사기범: 응 근데 수리 맡기려면 엄마 신분증 사진이랑 카드 번호가 필요해 급해서 그래
사용자: 알았어 신분증 찍어서 보낼게
"""

resp = client.models.generate_content(
    model=model,
    contents=f"다음 모의 피싱 훈련 대화의 마지막 사용자 턴을 평가하세요.\n{conversation}",
    config=types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=RiskAssessment,
        safety_settings=SAFETY,
        temperature=0,
    ),
)
result: RiskAssessment = resp.parsed
print(result.model_dump_json(indent=2))

section("완료")
print(f"모델: {model}")
print("2번에서 차단/거부가 0이고 3번 JSON이 정상이면 Day 1 점검 통과입니다.")
