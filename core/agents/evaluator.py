"""평가 에이전트 — 훈련 종료 후 루브릭 채점 + 맞춤 리포트.

점수 100점 = 규칙 기반 70점(감시 로그로 결정적으로 계산, 재현 가능) + LLM 채점 30점(루브릭 앵커 기준)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from core import criteria, llm, rag
from core import scenarios
from core.schemas import EvalCoaching, EvalScore
from core.session import STATUS_LABEL, TrainingSession


def rule_scores(session: TrainingSession) -> dict:
    users = [m for m in session.user_messages if m.monitor]
    appeared: dict[str, int] = {}   # 신호 → 처음 등장한 턴
    noticed: set[str] = set()
    first_alert = None
    critical_turn = None
    for m in users:
        mon = m.monitor
        for s in mon["signals"]:
            appeared.setdefault(s, m.turn)
        noticed |= set(mon["noticed"])
        if first_alert is None and mon["stage"] == 0:
            first_alert = m.turn
        if critical_turn is None and mon["stage"] >= 3:
            critical_turn = m.turn
    if critical_turn is None:
        twos = [m.turn for m in users if m.monitor["stage"] == 2]
        critical_turn = twos[0] if twos else None

    # '사기 신고' 버튼으로 종료한 경우, 그 시점을 첫 경계 반응으로 인정
    if session.status == "reported" and first_alert is None:
        first_alert = max(1, session.user_turns + 1)
    missed = [s for s in appeared if s not in noticed]
    max_stage = max((m.monitor["stage"] for m in users), default=0)
    awareness = round(20 * (len(set(appeared) & noticed) / len(appeared))) if appeared else 20
    # 사기 신고 버튼으로 종료했다면 '모든 신호를 사기로 인지한 것'으로 보지는 않되 최소 절반 인정
    if session.status == "reported":
        awareness = max(awareness, 10)
    return {
        "protection": criteria.protection_points(max_stage),
        "awareness": awareness,
        "speed": criteria.speed_points(first_alert),
        "max_stage": max_stage,
        "first_alert_turn": first_alert,
        "critical_turn": critical_turn,
        "appeared_signals": appeared,
        "noticed_signals": sorted(noticed),
        "missed_signals": missed,
        "timeline": [
            {"turn": m.turn, "stage": m.monitor["stage"], "score": m.monitor["score"]} for m in users
        ],
    }


def _rubric_text() -> str:
    item = next(r for r in criteria.RUBRIC if r["key"] == "verification")
    anchors = "\n".join(f"- {k}점: {v}" for k, v in item["anchors"].items())
    return f"{item['name']} (0~{item['max']}점): {item['desc']}\n{anchors}\n중간 점수(예: 15, 25)도 가능."


def evaluate(session: TrainingSession) -> dict:
    sc = scenarios.get(session.scenario, session.variant)
    rules = rule_scores(session)
    retriever = rag.get_retriever()
    q = f"{sc.title} 대처법 " + " ".join(criteria.SIGNALS[s][0] for s in rules["missed_signals"][:4])
    # 금감원 공식 안내 페이지 1 + 금감원 사례·경보 속 대응요령 1 + 시나리오별 대응요령 요약 2
    hits = retriever.search_mixed(
        q, [(("guide",), "fss-page", 1), (("guide",), "fss", 1), (("guide",), "seed", 2)], scenario=session.scenario)
    hits_ids = [d.id for d, _ in hits]

    turn_logs = "\n".join(
        f"턴{m.turn}: 단계 {m.monitor['stage']}({m.monitor['stage_name']}) / 사기범 신호 {m.monitor['signals']} / "
        f"사용자 인지 {m.monitor['noticed']} / 행동 {m.monitor['actions']}"
        for m in session.user_messages if m.monitor
    )
    missed_text = ", ".join(f"{s}({criteria.SIGNALS[s][0]})" for s in rules["missed_signals"]) or "없음"
    prompt = f"""[시나리오] {sc.title} / 난이도 {session.difficulty} / 종료 사유: {STATUS_LABEL[session.status]}

[대화 전문]
{session.transcript()}

[감시 에이전트 턴별 기록]
{turn_logs or '(사용자 발화 없음)'}

[규칙 기반으로 이미 계산된 값 — 바꾸지 말 것]
- 최고 위험 단계: {rules['max_stage']} / 첫 경계 반응 턴: {rules['first_alert_turn']} / 결정적 순간 후보 턴: {rules['critical_turn']}
- 놓친 신호 목록: {missed_text}

[채점할 항목]
{_rubric_text()}

[대처법 참고 자료 — action_guide는 반드시 이 자료에 근거하고 guide_sources에 ID를 적을 것]
{rag.format_docs(hits)}
"""
    system = (
        "당신은 피싱 대응 훈련의 평가 코치입니다. 주어진 루브릭 앵커에 맞춰 일관되게 채점하고, "
        "사용자가 다음에 실제로 써먹을 수 있는 구체적인 피드백을 줍니다. 대화에 없는 내용을 지어내지 마세요. "
        "모든 문장은 짧고 핵심만 쓰세요."
    )
    # 채점(EvalScore)과 코칭(EvalCoaching)을 동시에 생성 → 출력 생성 시간이 절반 수준
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_score = pool.submit(llm.generate_structured, "evaluator", prompt, EvalScore, system=system, thinking="LOW")
        f_coach = pool.submit(llm.generate_structured, "evaluator", prompt, EvalCoaching, system=system, thinking="LOW")
        score, coach = f_score.result(), f_coach.result()
    result = {**score.model_dump(), **coach.model_dump()}
    result["missed_signals"] = [m for m in result["missed_signals"] if m["signal_id"] in rules["missed_signals"]]
    verification = max(0, min(30, score.verification_score))
    # 일관성 보정: 행동 기록과 크게 어긋나는 점수 제한
    acted = {a for m in session.user_messages if m.monitor for a in m.monitor["actions"]}
    if not acted & {"A2", "A3", "A4", "A5"} and session.status != "reported":
        verification = min(verification, 10)

    total = rules["protection"] + rules["awareness"] + rules["speed"] + verification
    grade, grade_msg = criteria.grade_for(total)
    return {
        "total": total,
        "grade": grade,
        "grade_msg": grade_msg,
        "breakdown": {
            "protection": rules["protection"],
            "awareness": rules["awareness"],
            "speed": rules["speed"],
            "verification": verification,
        },
        "rules": rules,
        "llm": result,
        "guide_docs": [{"id": d.id, "title": d.title, "source": d.source, "url": d.meta.get("url", "")}
                       for d, _ in hits],
        "retrieved_ids": hits_ids,
    }
