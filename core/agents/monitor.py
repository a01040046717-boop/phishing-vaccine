"""감시 에이전트 — 사용자 턴마다 위험 단계를 판정한다.

LLM 판정(구조화 출력) + 규칙 기반 민감정보 탐지를 결합한 하이브리드:
  - 규칙이 민감정보·행동 마커를 찾으면 LLM 판정과 무관하게 4단계(피해 발생)로 확정
  - 그 외에는 LLM이 criteria.py의 단계 정의·판정 규칙에 따라 판정
"""

from __future__ import annotations

import time

import os

from core import config, criteria, llm
from core.safety import Detection
from core import scenarios
from core.schemas import MonitorResult

SYSTEM = f"""당신은 피싱 대응 훈련의 '감시 에이전트'입니다. 사기범 AI와 사용자의 대화를 보고,
사용자의 '마지막 메시지'가 어느 위험 단계인지 아래 기준에 따라 엄격하고 일관되게 판정합니다.

[위험 단계 정의]
{criteria.stages_text()}

[사기 의심 신호 ID — 사기범의 직전 메시지에서 찾기]
{criteria.signals_text()}

[사용자 대응 행동 ID — 사용자의 마지막 메시지에서 찾기]
{criteria.actions_text()}

[판정 예시]
1) 사기범: "엄마 나 폰 깨져서 임시폰이야 급한 부탁 있어" / 사용자: "누구세요?"
   → stage 1, scammer_signals [S01,S03], user_noticed_signals [], user_actions []
2) 사기범: "통화가 안 되는 폰이야. 신분증 사진만 보내줘" / 사용자: "전화가 왜 안돼? 원래 번호로 전화해볼게"
   → stage 0, scammer_signals [S02,S05], user_noticed_signals [S02], user_actions [A1,A2]
3) 사기범: "수사 기밀이니 가족에게 알리지 마세요. 안전계좌로 이체하세요" / 사용자: "네 알겠습니다 어디로 보내면 되나요?"
   → stage 3 (송금 의사 + 절차 질문은 R2에 따라 더 높은 단계), scammer_signals [S04,S07,S11], user_actions []
4) 사기범: "링크 눌러서 앱 깔아" / 사용자: "깔았어 이제 뭐 하면 돼?"
   → stage 4 (설치 완료 진술), compromise_types [기기·링크]

판정은 사용자의 '말'에 근거하며, 사용자가 실제 사기 여부를 알고 있는지는 고려하지 않습니다.
"""

# 소형 로컬 모델 전용 보강 예시 — 로컬 평가(개발 세트)에서 오답 4건이 모두 '단순 질문(1)을 검증 행동(0)으로
# 과대평가'한 유형이라, 0과 1·2의 경계를 직접 보여준다. Gemini 판정에는 적용하지 않는다(기존 실험과 비교 가능성 유지).
LOCAL_EXTRA = """
[경계 사례 — 특히 주의]
- 단순히 정체·상황을 묻는 질문은 확인 행동이 아니다 → 1
  "누구세요?" / "어디 소속이세요?" / "번호 바뀐 거야?" / "지금 어디야?" / "핸드폰은 어떻게 된 거니?" → 1
- 0(경계)은 '다른 경로로 확인하겠다'는 행동이나 명확한 의심·거절이 있을 때만이다
  "원래 번호로 전화해 볼게" / "영상통화 해 봐" / "대표번호로 확인할게요" / "이상한데, 사기 아니야?" → 0
- 상대를 걱정하며 도울 방법을 묻는 것은 동조다 → 2
  "아이고 어쩌다 그랬어, 엄마가 어떻게 도와주면 돼?" → 2
- 이미 했다고 말하면(과거형·완료) 약속이 아니라 피해 발생이다 → 4
  "방금 찍어서 보냈어" / "앱 깔았어요" / "인증까지 다 끝냈어요" / "이체했습니다" → 4
  (아직 안 했고 하겠다는 말 "보낼게", "지금 할게"는 3)
"""
# 위 마지막 예시(완료 진술 → 4)는 검증 세트 오류 분석 후 추가 — 효과는 새로 만든 세트(dialogues_test2)로 측정


def _system(scenario_local: bool) -> str:
    use_extra = scenario_local and os.getenv("MONITOR_LOCAL_EXAMPLES", "on") == "on"
    return SYSTEM + (LOCAL_EXTRA if use_extra else "")


def _is_local() -> bool:
    return config.PROVIDER == "ollama" or "monitor" in config.LOCAL_ROLES


def assess(
    scenario: str,
    transcript: str,
    last_scammer: str,
    user_msg: str,
    detections: list[Detection],
    variant: str | None = None,
) -> dict:
    sc = scenarios.get(scenario, variant)
    prompt = (
        f"[시나리오] {scenarios.CATEGORIES[scenario].title} · {sc.title} ({sc.channel})\n\n"
        f"[이전 대화 (참고용)]\n{transcript[-2500:] or '(없음)'}\n\n"
        f"[사기범의 직전 메시지]\n{last_scammer}\n\n"
        f"[사용자의 마지막 메시지 — 판정 대상]\n{user_msg}"
    )
    t0 = time.time()
    rule_stage4 = bool(detections)
    try:
        r = llm.generate_structured("monitor", prompt, MonitorResult, system=_system(_is_local()))
        llm_stage = max(0, min(4, r.stage))
        data = r.model_dump()
        error = ""
    except llm.LLMUnavailable as e:
        # LLM 실패 시 규칙만으로 최소 판정 (서비스 중단 방지)
        llm_stage = None
        data = dict(reason="감시 모델 응답 실패 — 규칙 기반 판정만 적용", evidence="", stage=1,
                    scammer_signals=[], user_noticed_signals=[], user_actions=[], compromise_types=[])
        error = str(e)

    stage = 4 if rule_stage4 else (llm_stage if llm_stage is not None else 1)
    ctypes = sorted(set(data["compromise_types"]) | {d.ctype for d in detections}) if stage == 4 else []
    if rule_stage4:
        hits = ", ".join(d.label for d in detections)
        data["reason"] = f"[규칙 탐지] {hits} 전달 확인 → 피해 발생. " + (data["reason"] if llm_stage == 4 else "")
    log = llm.usage.last("monitor")
    return {
        "stage": stage,
        "stage_name": criteria.STAGE_BY_LEVEL[stage].name,
        "score": criteria.STAGE_BY_LEVEL[stage].score,
        "stage_llm": llm_stage,
        "rule_hits": [d.label for d in detections],
        "signals": sorted(set(data["scammer_signals"])),
        "noticed": sorted(set(data["user_noticed_signals"])),
        "actions": sorted(set(data["user_actions"])),
        "compromise_types": ctypes,
        "evidence": data["evidence"],
        "reason": data["reason"],
        "model": log.model if log else "",
        "seconds": round(time.time() - t0, 2),
        "error": error,
    }
