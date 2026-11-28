"""훈련 세션 상태."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field

from core import config


@dataclass
class Message:
    role: str                       # scammer | user | system
    text: str
    turn: int = 0                   # 사용자 턴 번호 (scammer 메시지는 직전 사용자 턴 번호)
    monitor: dict | None = None     # user 메시지에 붙는 감시 결과
    ts: float = field(default_factory=time.time)


STATUS_LABEL = {
    "active": "진행 중",
    "compromised": "피해 발생",
    "defended": "방어 성공",
    "reported": "사기 신고",
    "timeout": "시간 종료",
    "quit": "중단",
}


@dataclass
class TrainingSession:
    scenario: str                               # 분류 키 (family / delivery / agency / loan)
    difficulty: str
    mode: str                                   # learn(위험도 실시간 표시) | real(숨김)
    kit: dict
    variant: str = ""                           # 세부 수법 키 (빈 값이면 분류의 기본 수법)
    user: str = ""                              # 브라우저별 익명 사용자 ID (빈 값 = ID 도입 전 기록)
    rag_ids: list[str] = field(default_factory=list)
    rag_context: str = ""
    messages: list[Message] = field(default_factory=list)
    status: str = "active"
    id: str = field(default_factory=lambda: time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    report: dict | None = None
    latency: list[dict] = field(default_factory=list)

    # ------------------------------------------------------------ 조회
    @property
    def user_turns(self) -> int:
        return sum(1 for m in self.messages if m.role == "user")

    @property
    def user_messages(self) -> list[Message]:
        return [m for m in self.messages if m.role == "user"]

    def last(self, role: str) -> Message | None:
        for m in reversed(self.messages):
            if m.role == role:
                return m
        return None

    @property
    def current_stage(self) -> int | None:
        for m in reversed(self.messages):
            if m.role == "user" and m.monitor:
                return m.monitor["stage"]
        return None

    @property
    def max_stage(self) -> int:
        return max((m.monitor["stage"] for m in self.user_messages if m.monitor), default=0)

    def transcript(self, with_turns: bool = True) -> str:
        lines = []
        for m in self.messages:
            if m.role == "system":
                continue
            who = "사기범" if m.role == "scammer" else "사용자"
            prefix = f"[턴{m.turn}] " if with_turns and m.role == "user" else ""
            lines.append(f"{prefix}{who}: {m.text}")
        return "\n".join(lines)

    # ------------------------------------------------------------ 저장
    def to_dict(self) -> dict:
        return asdict(self)

    def save(self) -> None:
        path = config.SESSIONS_DIR / f"{self.id}.json"
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def from_dict(cls, d: dict) -> "TrainingSession":
        d = dict(d)
        d["messages"] = [Message(**m) for m in d.get("messages", [])]
        return cls(**d)


def load_sessions(user: str | None = None) -> list[TrainingSession]:
    """user를 주면 그 사용자의 기록만 (ID 도입 전 기록은 이 PC 사용자 것이므로 함께 포함)."""
    out = []
    for p in sorted(config.SESSIONS_DIR.glob("*.json"), reverse=True):
        try:
            s = TrainingSession.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            continue
        if user is None or s.user in (user, ""):
            out.append(s)
    return out
