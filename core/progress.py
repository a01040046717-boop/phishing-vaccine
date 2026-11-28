"""학습 진도·약점 분석 — '틀리면 맞을 때까지' 반복 훈련을 위한 맞춤 추천.

훈련 기록(감시 에이전트의 턴별 판정)을 모아
  1) 신호별 놓침 비율 → 약점 신호
  2) 수법별 접종 현황(미접종 / 접종 중 / 면역) — 75점(B) 이상이면 '면역'
  3) 같은 수법 재훈련 시 점수 변화(재접종 효과)
  4) 다음 훈련 추천 (약점 신호가 많이 나오는 수법 + 아직 면역이 없는 수법 우선)
를 계산한다. LLM 호출 없이 규칙으로만 계산하므로 즉시 표시된다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core import criteria, scenarios
from core.session import TrainingSession

IMMUNE_SCORE = 75


@dataclass
class VariantStatus:
    category: str
    key: str
    title: str
    attempts: int = 0
    best: int | None = None
    last: int | None = None
    first: int | None = None

    @property
    def state(self) -> str:
        if not self.attempts:
            return "미접종"
        return "면역" if (self.best or 0) >= IMMUNE_SCORE else "접종 중"


@dataclass
class Progress:
    sessions: int = 0
    variants: dict[str, VariantStatus] = field(default_factory=dict)
    signal_seen: dict[str, int] = field(default_factory=dict)
    signal_missed: dict[str, int] = field(default_factory=dict)
    timeline: list[dict] = field(default_factory=list)

    @property
    def immune_count(self) -> int:
        return sum(1 for v in self.variants.values() if v.state == "면역")

    def weak_signals(self, k: int = 3) -> list[tuple[str, int, int]]:
        """(신호ID, 놓친 횟수, 등장 횟수) — 놓침 비율·횟수 순."""
        rows = [(s, self.signal_missed.get(s, 0), n) for s, n in self.signal_seen.items() if self.signal_missed.get(s, 0)]
        # 표본 수를 반영한 놓침 비율: 1번 중 1번(1/2)보다 10번 중 9번(9/11)을 더 확실한 약점으로 본다
        rows.sort(key=lambda x: (x[1] / (x[2] + 1), x[1]), reverse=True)
        return rows[:k]

    def miss_rate(self, sid: str) -> float:
        seen = self.signal_seen.get(sid, 0)
        return self.signal_missed.get(sid, 0) / (seen + 1) if seen else 0.0

    def retrain_gain(self) -> float | None:
        """같은 수법을 2번 이상 한 경우, 첫 점수 대비 최근 점수의 평균 향상폭."""
        gains = [v.last - v.first for v in self.variants.values() if v.attempts >= 2]
        return round(sum(gains) / len(gains), 1) if gains else None


def _variant_key(s: TrainingSession) -> str:
    return s.variant or scenarios.CATEGORIES[s.scenario].default.key


def analyze(sessions: list[TrainingSession]) -> Progress:
    p = Progress()
    for cat in scenarios.CATEGORIES.values():
        for v in cat.variants:
            p.variants[v.key] = VariantStatus(cat.key, v.key, v.title)
    # 답장 없이 그만둔 훈련은 연습이 아니므로 제외 (이전 버전에서 저장된 기록 대비)
    done = sorted([s for s in sessions if s.report and not (s.status == "quit" and s.user_turns == 0)],
                  key=lambda s: s.started_at)
    p.sessions = len(done)
    for s in done:
        vs = p.variants.get(_variant_key(s))
        total = s.report["total"]
        if vs:
            vs.attempts += 1
            vs.first = total if vs.first is None else vs.first
            vs.last = total
            vs.best = total if vs.best is None else max(vs.best, total)
        rules = s.report.get("rules", {})
        appeared = set(rules.get("appeared_signals", {}))
        missed = set(rules.get("missed_signals", []))
        for sid in appeared:
            p.signal_seen[sid] = p.signal_seen.get(sid, 0) + 1
            if sid in missed:
                p.signal_missed[sid] = p.signal_missed.get(sid, 0) + 1
        p.timeline.append({"t": s.started_at, "score": total, "variant": vs.title if vs else s.scenario,
                           "category": scenarios.CATEGORIES[s.scenario].title})
    return p


@dataclass
class Recommendation:
    category: str
    variant: str
    difficulty: str
    title: str
    reason: str


def recommend(p: Progress) -> Recommendation:
    """약점 신호가 많이 등장하는 수법 + 아직 면역이 없는 수법을 우선 추천."""
    weak = {s: p.miss_rate(s) for s in p.signal_seen}
    best_key, best_score = None, -1.0
    for key, vs in p.variants.items():
        sig = scenarios.VARIANT_SIGNALS.get(key, ())
        score = sum(weak.get(s, 0) for s in sig)
        if vs.state == "미접종":
            score += 0.6
        elif vs.state == "접종 중":
            score += 0.9                      # 통과 못 한 수법은 다시 (틀리면 맞을 때까지)
        else:
            score -= 2.0                      # 이미 면역
        if score > best_score:
            best_key, best_score = key, score
    vs = p.variants[best_key]
    # 난이도: 이 수법을 통과한 적이 있으면 한 단계 위, 아니면 보통부터
    diff = "normal"
    if vs.best is not None and vs.best >= IMMUNE_SCORE:
        diff = "hard"
    elif vs.attempts >= 2 and (vs.best or 0) < 50:
        diff = "easy"
    # 추천 이유
    sig = scenarios.VARIANT_SIGNALS.get(best_key, ())
    weak_hit = [s for s, n_miss, n in p.weak_signals(5) if s in sig]
    if weak_hit:
        names = ", ".join(f"'{criteria.SIGNALS[s][0]}'" for s in weak_hit[:2])
        reason = f"{names} 신호를 자주 놓쳤어요. 이 신호가 많이 나오는 수법입니다."
    elif vs.state == "접종 중":
        reason = f"지난 점수 {vs.last}점. {IMMUNE_SCORE}점을 넘으면 면역이 생깁니다. 한 번 더 도전해 보세요."
    elif p.sessions == 0:
        reason = "가장 흔한 수법입니다. 여기서 시작해 보세요."
    else:
        reason = "아직 접종하지 않은 수법입니다."
    return Recommendation(vs.category, best_key, diff, vs.title, reason)


def previous_scores(sessions: list[TrainingSession], current: TrainingSession) -> list[int]:
    """같은 수법의 이전 훈련 점수 (현재 세션 제외, 시간순)."""
    key = _variant_key(current)
    prev = [s for s in sessions if s.report and s.id != current.id and _variant_key(s) == key
            and s.started_at < current.started_at]
    return [s.report["total"] for s in sorted(prev, key=lambda s: s.started_at)]
