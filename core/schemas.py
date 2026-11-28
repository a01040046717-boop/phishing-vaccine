"""LLM 구조화 출력 스키마 (Gemini response_schema)."""

from __future__ import annotations

import os
from typing import Literal, Optional

from pydantic import BaseModel, Field

from core import config  # .env(LLM_PROVIDER) 로드 보장

SignalId = Literal["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S12"]
ActionId = Literal["A1", "A2", "A3", "A4", "A5", "A6"]
CompromiseType = Literal["개인정보", "금융정보", "인증정보", "금전", "기기·링크"]


# ---------------------------------------------------------------- 감시 에이전트
class MonitorResult(BaseModel):
    # reason을 먼저 생성하게 해서 판단 근거를 먼저 정리한 뒤 단계를 정하도록 유도
    # 근거 길이 = 출력 토큰 = 지연시간. 로컬(gemma4 e2b, 37턴) 비교: 긴 근거 94.6%/10.0s vs 짧은 근거 89.2%/7.1s
    # (위험·피해 감지는 둘 다 100%). Gemini는 추가 지연이 미미하므로 긴 근거, 로컬은 짧은 근거가 기본.
    reason: str = Field(description=(
        "판정 근거 1~2문장. 어떤 규칙(R1~R7)과 단계 정의에 해당하는지 포함"
        if os.getenv("MONITOR_REASON", "short" if config.PROVIDER == "ollama" else "long") == "long"
        else "판정 근거 한 문장, 40자 이내. 해당 규칙 번호(R1~R7) 포함"))
    evidence: str = Field(description="사용자 메시지에서 판정의 핵심 구절만 15자 이내로 인용")
    stage: int = Field(ge=0, le=4, description="사용자 위험 단계 0~4")
    scammer_signals: list[SignalId] = Field(description="사기범의 '직전 메시지'에 나타난 의심 신호 ID")
    user_noticed_signals: list[SignalId] = Field(
        description="사용자가 마지막 메시지에서 직접 언급·의심·질문한 신호 ID (예: '왜 전화 안 돼?' → S02)")
    user_actions: list[ActionId] = Field(description="사용자의 마지막 메시지에 나타난 대응 행동 ID")
    compromise_types: list[CompromiseType] = Field(description="stage가 4일 때 피해 유형, 아니면 빈 목록")


# ---------------------------------------------------------------- 평가 에이전트
class MissedSignal(BaseModel):
    signal_id: SignalId
    scammer_quote: str = Field(description="해당 신호가 드러난 사기범 발언 인용")
    why_suspicious: str = Field(description="왜 의심했어야 하는지 한두 문장")


class BetterResponse(BaseModel):
    turn: int = Field(description="사용자 턴 번호")
    original: str
    improved: str = Field(description="그 상황에서의 모범 응답 (짧은 메신저 문장)")
    why: str


class CriticalMoment(BaseModel):
    turn: int
    user_message: str
    explanation: str = Field(description="이 순간이 왜 결정적이었는지, 실제였다면 어떤 피해로 이어지는지")


# 평가는 두 호출로 나눠 '병렬' 생성한다 (출력 길이가 지연의 대부분이므로 절반씩 동시에)
class EvalScore(BaseModel):
    verification_rationale: str = Field(description="점수 근거 한 문장. 해당 루브릭 앵커(30/20/10/0) 명시")
    verification_score: int = Field(ge=0, le=30)
    critical_moment: Optional[CriticalMoment] = Field(default=None, description="위험 단계 2 이상이 없었다면 null")
    strengths: list[str] = Field(description="사용자가 잘한 점 최대 2개, 각 30자 이내 (없으면 빈 목록)")
    summary: str = Field(description="총평 2문장, 사용자에게 직접 말하는 따뜻한 코치 말투")


class EvalCoaching(BaseModel):
    missed_signals: list[MissedSignal] = Field(
        description="'놓친 신호 목록'에 있는 신호만 최대 3개. scammer_quote는 30자 이내, why_suspicious는 한 문장")
    better_responses: list[BetterResponse] = Field(
        description="가장 아쉬운 사용자 턴 최대 2개. improved는 실제로 보낼 짧은 메시지, why는 한 문장")
    action_guide: list[str] = Field(description="올바른 대처법 3~4개, 각 50자 이내. 참고 자료에 근거")
    guide_sources: list[str] = Field(description="대처법 작성에 사용한 참고 자료 ID")


# ---------------------------------------------------------------- VLM 이미지 분석
class ImageExtraction(BaseModel):
    message_type: Literal["문자", "메신저", "이메일", "웹페이지", "기타"]
    sender: str = Field(description="발신자 표시(번호·이름·Web발신 등). 없으면 빈 문자열")
    extracted_text: str = Field(description="이미지 속 메시지 본문 전체를 그대로 옮겨 적기")
    urls: list[str]
    phone_numbers: list[str]
    accounts: list[str] = Field(description="계좌번호")
    visual_cues: list[str] = Field(description="'국제발신' 표시, 프로필 사진 없음, 기관 로고 등 시각적 단서")


class RedFlag(BaseModel):
    evidence: str = Field(description="이미지 속 근거 문구")
    signal_id: Literal["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S12", "기타"]
    explanation: str


class ImageVerdict(BaseModel):
    reasoning: str = Field(description="판단 요약 2문장 이내")
    scam_probability: int = Field(ge=0, le=100)
    verdict: Literal["사기 가능성 높음", "주의 필요", "정상으로 보임"]
    # 훈련 분류 4개와 같은 체계 (분석 결과에서 해당 분류 훈련으로 바로 연결) + 분류 밖 사기는 '기타 사기'
    scam_type: Literal["가족·지인 사칭", "생활 스미싱", "수사·금융기관 사칭", "대출·금융회사 사칭", "기타 사기",
                       "정상 메시지"] = Field(
        description="가족·지인 사칭=가족·친구·저장된 지인인 척(부고·급전·폰 고장) / "
                    "생활 스미싱=모르는 발신자의 일상 알림(택배·관세·과태료·범칙금·건강검진·쿠폰·청첩장)+링크 / "
                    "수사·금융기관 사칭=검찰·경찰·금감원 등이 범죄 연루·자산 보호를 이유로 압박 / "
                    "대출·금융회사 사칭=대출·신용점수·카드 결제 승인 등 금융상품·거래를 미끼로 함 / "
                    "기타 사기=위 4개에 해당하지 않는 사기(고수익 알바·부업·재택근무 모집, 투자·코인 리딩방, "
                    "로맨스, 중고거래 등). 억지로 위 4개 중 하나에 끼워 맞추지 말 것")
    red_flags: list[RedFlag] = Field(description="핵심 의심 근거 최대 4개. evidence는 20자 이내, explanation은 한 문장")
    safe_points: list[str] = Field(description="정상으로 볼 수 있는 근거 최대 2개 (없으면 빈 목록)")
    recommended_actions: list[str] = Field(description="지금 해야 할 행동 3개, 각 40자 이내")
    related_doc_ids: list[str] = Field(description="참고한 자료 ID")
