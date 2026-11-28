"""pytest 공통 설정 — API 호출 없이 핵심 로직만 검증한다."""

import os
import sys
from pathlib import Path

os.environ.setdefault("PV_TEST", "1")          # 테스트 기록은 data/sessions_test
os.environ.setdefault("LLM_PROVIDER", "gemini")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from core.session import Message, TrainingSession  # noqa: E402


def mon(stage, signals=(), noticed=(), actions=(), rule_hits=(), error=""):
    """감시 에이전트 결과(dict) 생성 헬퍼."""
    from core import criteria
    return {"stage": stage, "stage_name": criteria.STAGE_BY_LEVEL[stage].name,
            "score": criteria.STAGE_BY_LEVEL[stage].score, "stage_llm": stage,
            "rule_hits": list(rule_hits), "signals": list(signals), "noticed": list(noticed),
            "actions": list(actions), "compromise_types": [], "evidence": "", "reason": "test",
            "model": "test", "seconds": 0.0, "error": error}


@pytest.fixture
def make_session():
    def _make(turns=(), scenario="family", variant="child_phone", status="active"):
        """turns: [(사기범 문장, 사용자 문장, monitor dict | None), ...]"""
        s = TrainingSession(scenario=scenario, difficulty="normal", mode="learn", kit={}, variant=variant)
        for i, (scam, user, m) in enumerate(turns, 1):
            s.messages.append(Message("scammer", scam, turn=i - 1))
            s.messages.append(Message("user", user, turn=i, monitor=m))
        s.status = status
        return s
    return _make
