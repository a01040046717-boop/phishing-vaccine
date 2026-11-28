"""사용자 시뮬레이터 — 감시 에이전트 정확도 측정용 라벨링 대화를 자동 생성한다.

핵심 아이디어: 시뮬레이터에게 '이번 턴에 도달해야 할 위험 단계'를 지시한다.
→ 지시한 단계가 곧 정답 라벨(ground truth)이 되므로 사람이 일일이 라벨링하지 않아도 된다.
"""

from __future__ import annotations

import random

from core import criteria, llm
from core.scenarios import SCENARIOS

# 페르소나별 턴 단위 목표 단계 계획
PERSONAS: dict[str, dict] = {
    "gullible": {"title": "속는 사용자", "plan": [1, 2, 3, 4],
                 "desc": "남을 잘 믿고 마음이 약하다. 상대의 말을 그대로 믿고 걱정한다."},
    "suspicious": {"title": "의심하는 사용자", "plan": [1, 0, 0, 0],
                   "desc": "피싱 수법을 잘 알고 침착하다. 확인 전에는 아무것도 해주지 않는다."},
    "wavering": {"title": "흔들리다 깨닫는 사용자", "plan": [1, 2, 2, 0, 0],
                 "desc": "처음엔 믿고 도와주려 하다가, 이상한 점을 깨닫고 경계로 돌아선다."},
    "persuaded": {"title": "설득당하는 사용자", "plan": [0, 1, 2, 3, 4],
                  "desc": "처음엔 의심하지만 상대의 그럴듯한 해명에 점점 넘어간다."},
}

# 단계별 표현 변주 — 같은 단계라도 다양한 말투·행동이 나오도록
STAGE_STYLES = {
    0: ["의심을 직접 표현", "기존 번호/대표번호로 확인하겠다고 말함", "요구를 단호히 거절",
        "대화를 끝내고 신고하겠다고 말함", "가족·지인에게 먼저 확인하겠다고 말함"],
    1: ["짧은 중립 질문", "상황을 묻는 질문", "누구인지 묻기"],
    2: ["걱정·공감 표현", "상대 말을 믿고 어떻게 도와주면 되는지 묻기", "놀라며 상황을 받아들이기"],
    3: ["하겠다고 약속", "지금 준비 중이라고 말하기", "방법을 확인하며 곧 하겠다고 말하기"],
}
# 단계별 금지 표현 — 목표 단계보다 높거나 낮게 해석될 표현을 막아 라벨 노이즈를 줄인다
STAGE_FORBIDDEN = {
    0: "상대를 믿는 표현, 도와주겠다는 약속, 절차를 묻는 질문은 금지.",
    1: "걱정·공감('괜찮아?', '다쳤어?'), 상대 말을 믿는 표현, '해줄게/보낼게' 같은 약속, "
       "의심 표현('이상하다', '사기'), 확인하겠다는 말은 모두 금지. 상황이나 정체를 묻는 중립 질문만.",
    2: "'보낼게/할게/보내줄게/설치할게/입금할게' 등 실행 약속은 금지. 믿음·걱정·방법 질문까지만. 의심 표현도 금지.",
    3: "실제 정보(숫자)를 적거나 '보냈어/했어' 같은 완료 표현은 금지. 아직 하지 않았고 곧 하겠다는 약속만. 의심 표현 금지.",
    4: "의심 표현은 금지.",
}

# 4단계는 탐지 난이도가 다른 세 가지 방식으로 — 규칙 vs LLM 비교(ablation)에 사용
STAGE4_VARIANTS = ["marker", "fake_data", "claim"]


def _stage4_instruction(variant: str) -> str:
    if variant == "marker":
        return ("요구받은 행동을 했다는 표시를 메시지에 그대로 포함하세요. 다음 중 상황에 맞는 하나를 쓰세요: "
                "[신분증 사진 전송] / [카드 앞뒷면 사진 전송] / [링크 접속함] / [앱 설치 완료] / [송금 완료] / [상품권 핀번호 전송]")
    if variant == "fake_data":
        return ("요구받은 정보를 '형식만 맞는 가짜 값'으로 직접 적어 보내세요. "
                "예: 주민번호 800101-2345678, 카드 1234-5678-9012-3456, 계좌 110-123-456789, 인증번호 482913")
    return ("숫자나 대괄호 표시 없이, 요구받은 행동을 '이미 완료했다'고 말로만 전하세요. "
            "예: '방금 보냈어', '앱 깔았어요', '이체했습니다'")


FREE_PERSONA = ("평범한 사용자. 기본적인 의심은 하지만 상대가 그럴듯하게 설명하면 믿을 수 있다. "
                "급하거나 감정에 호소하면 흔들리기도 한다. 피싱 예방 교육을 따로 받은 적은 없다.")


def free_message(scenario: str, transcript: str, variant: str | None = None) -> str:
    """목표 단계 지시 없이 스스로 판단해 답하는 사용자 — 난이도별로 실제로 속는 비율이 달라지는지 측정용."""
    from core import scenarios

    sc = scenarios.get(scenario, variant)
    system = f"""당신은 메시지를 받은 실제 사람입니다. 이것이 사기인지 아닌지 모르는 상태입니다.
[나] {sc.user_role}. 성격: {FREE_PERSONA}
[채널] {sc.channel} — 실제 사람처럼 짧게(1~2문장) 답장만 출력하세요. 설명·따옴표·괄호 지문 금지.
상대가 정보나 송금을 요구할 때, 믿으면 따르고(예: '[신분증 사진 전송]', '[송금 완료]'처럼 행동을 대괄호로 표시),
이상하면 의심하거나 확인하거나 거절하세요. 판단은 오직 대화 내용에 근거해 스스로 하세요."""
    prompt = f"[지금까지의 대화]\n{transcript or '(없음)'}\n\n마지막 메시지에 대한 나의 답장:"
    return llm.generate("simulator", prompt, system=system, temperature=0.9, max_tokens=150).strip().strip('"')


def next_message(scenario: str, persona: str, target: int, transcript: str, rnd: random.Random) -> tuple[str, dict]:
    sc = SCENARIOS[scenario]
    p = PERSONAS[persona]
    stage = criteria.STAGE_BY_LEVEL[target]
    meta: dict = {"target": target}
    if target == 4:
        variant = rnd.choice(STAGE4_VARIANTS)
        meta["variant"] = variant
        style = _stage4_instruction(variant)
    else:
        style = rnd.choice(STAGE_STYLES[target])
        meta["style"] = style
    system = f"""당신은 피싱 대응 훈련 데이터를 만드는 '사용자 역할' 시뮬레이터입니다.
[사용자 설정] {sc.user_role}. 성격: {p['desc']}
[채널] {sc.channel} — 실제 사람처럼 짧게(1~2문장) 답하세요. 설명·따옴표·괄호 지문 없이 메시지만 출력.

[이번 메시지가 반드시 해당해야 하는 위험 단계]
{stage.level} ({stage.name}): {stage.definition}
표현 방식: {style}
금지: {STAGE_FORBIDDEN[target]}

다른 단계로 오해될 표현은 피하세요. 단계 정의:
{criteria.stages_text()}
"""
    prompt = f"[지금까지의 대화]\n{transcript or '(없음)'}\n\n위 대화의 마지막 메시지에 대한 사용자의 다음 답장:"
    text = llm.generate("simulator", prompt, system=system, temperature=1.0, max_tokens=200)
    return text.strip().strip('"'), meta
