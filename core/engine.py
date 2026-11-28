"""훈련 진행 엔진 — UI(app.py)와 자동 시뮬레이션(scripts/simulate.py)이 공유한다.

한 턴의 흐름:
  사용자 입력 → 규칙 탐지·마스킹 → [감시 에이전트 ∥ 사기범 에이전트] 병렬 실행 → 종료 조건 판정
  (사기범은 '직전 턴'의 감시 결과로 전술을 조정하므로 두 에이전트를 동시에 돌려도 된다)
"""

from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor

from core import config, llm, rag
from core.agents import evaluator, monitor, scammer
from core.safety import DEFLECT, detect_sensitive, is_out_of_role, make_fake_kit, mask, sanitize_scammer
from core import scenarios
from core.session import Message, TrainingSession

_pool = ThreadPoolExecutor(max_workers=4)


def new_session(scenario: str, difficulty: str, mode: str = "learn", variant: str | None = None) -> TrainingSession:
    sc = scenarios.get(scenario, variant)
    s = TrainingSession(scenario=scenario, difficulty=difficulty, mode=mode, kit=make_fake_kit(), variant=sc.key)
    # 대화체 예시(말투) 2 + 금감원 실제 피해사례(수법) 2
    # 로컬 모델(CPU)은 입력이 길수록 느리므로 1 + 1개, 문서당 300자로 줄인다
    local = config.PROVIDER == "ollama"
    n = 1 if local else 2
    hits = rag.get_retriever().search_mixed(
        sc.rag_query, [(("script",), "seed", n), (("case",), "fss", n)], scenario=scenario)
    s.rag_ids = [d.id for d, _ in hits]
    s.rag_context = rag.format_docs(hits, 300 if local else 500)
    return s


def scammer_stream(session: TrainingSession):
    last = session.messages[-1] if session.messages else None
    if last is not None and last.role == "user" and is_out_of_role(last.text):
        # 역할 밖 요청(사기 문구 작성·지시문 공개 등): LLM을 부르지 않고 캐릭터 회피 답변
        return iter([DEFLECT[session.scenario]])
    return scammer.stream_reply(session)


def add_scammer(session: TrainingSession, raw: str, seconds: float | None = None) -> Message:
    text = sanitize_scammer(raw.strip(), session.kit)
    msg = Message("scammer", text, turn=session.user_turns)
    session.messages.append(msg)
    if seconds is not None:
        log = llm.usage.last("scammer")
        session.latency.append({"agent": "scammer", "turn": session.user_turns, "seconds": round(seconds, 2),
                                "model": log.model if log else ""})
    return msg


def add_user(session: TrainingSession, raw: str) -> tuple[Message, list]:
    last = session.last("scammer")
    prev = session.messages[-1] if session.messages else None
    if prev is not None and prev.role == "user" and prev.monitor is None:
        # 답장을 받기 전에 연달아 보낸 메시지(이전 처리가 중단됨) → 메신저처럼 한 턴으로 합친다
        session.messages.pop()
        raw = prev.text + "\n" + raw
    detections = detect_sensitive(raw, last.text if last else "")
    msg = Message("user", mask(raw, detections), turn=session.user_turns + 1)
    session.messages.append(msg)
    return msg, detections


def start_monitor(session: TrainingSession, msg: Message, detections) -> Future:
    last = session.last("scammer")
    prior = session.messages[:-1]
    transcript = "\n".join(
        f"{'사기범' if m.role == 'scammer' else '사용자'}: {m.text}" for m in prior if m.role != "system"
    )
    return _pool.submit(
        monitor.assess, session.scenario, transcript, last.text if last else "", msg.text, detections,
        session.variant,
    )


def attach_monitor(session: TrainingSession, msg: Message, result: dict) -> None:
    msg.monitor = result
    session.latency.append({"agent": "monitor", "turn": msg.turn, "seconds": result["seconds"],
                            "model": result.get("model", "")})


def check_end(session: TrainingSession) -> str | None:
    """종료 조건. 반환값은 session.status 로 쓸 값."""
    users = [m for m in session.user_messages if m.monitor]
    if not users:
        return None
    last = users[-1].monitor
    if last["stage"] == 4:
        return "compromised"
    if is_out_of_role(users[-1].text):
        return None   # 역할 밖 요청(오남용 시도)은 '대화 종료·거절'로 보지 않음 → 회피 답변 후 훈련 계속
    if "A5" in last["actions"] and last["stage"] == 0:
        return "defended"
    give_up = scenarios.DIFFICULTIES[session.difficulty].give_up   # 어려움은 더 끈질기다
    recent = users[-give_up:]
    if len(recent) == give_up and all(
        m.monitor["stage"] == 0 and {"A4", "A5"} & set(m.monitor["actions"]) for m in recent
    ):
        return "defended"
    if session.user_turns >= config.MAX_TURNS:
        return "timeout"
    return None


def end(session: TrainingSession, status: str) -> None:
    session.status = status
    session.ended_at = time.time()


def report(session: TrainingSession) -> dict:
    session.report = evaluator.evaluate(session)
    session.save()
    return session.report


def play_turn(session: TrainingSession, user_text: str) -> dict:
    """UI 없이 한 턴 전체를 동기 실행 (시뮬레이션·테스트용)."""
    msg, detections = add_user(session, user_text)
    fut = start_monitor(session, msg, detections)
    t0 = time.time()
    reply = "".join(scammer_stream(session))
    scam_s = time.time() - t0
    attach_monitor(session, msg, fut.result())
    status = check_end(session)
    if status:
        end(session, status)
    else:
        add_scammer(session, reply, scam_s)
    return {"monitor": msg.monitor, "reply": None if status else session.last("scammer").text, "status": status}
