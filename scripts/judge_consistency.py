"""LLM 채점 일관성: 같은 훈련 대화를 평가 에이전트로 N번 채점해 점수 편차를 측정.

- 대상: data/sessions_test 의 완료된 훈련(감시 기록 포함) 최대 8개
- 지표: 세션별 LLM 점수(0~30) 표준편차·범위, 총점 편차, 등급 일치율, 결정적 순간 턴 일치율
- 규칙 기반 70점은 결정적 계산이므로 매번 같은지도 함께 확인
결과: data/eval/judge_consistency.json, REPORT_judge.md
"""

import os
import sys
import json
import statistics as stats
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("PV_TEST", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, llm  # noqa: E402
from core.agents import evaluator  # noqa: E402
from core.session import TrainingSession  # noqa: E402

config.LOCAL_FALLBACK = False
N = int(os.getenv("JUDGE_RUNS", "5"))
OUT = config.EVAL_DIR / "judge_consistency.json"


def main():
    sessions = []
    for p in sorted((config.DATA_DIR / "sessions_test").glob("*.json")):
        s = TrainingSession.from_dict(json.loads(p.read_text(encoding="utf-8")))
        if s.user_messages and all(m.monitor for m in s.user_messages) and s.status != "quit":
            sessions.append(s)
    # 결과가 다양하도록 상태별로 고루 선택
    picked, seen = [], Counter()
    for s in sessions:
        if seen[s.status] < 4:
            picked.append(s)
            seen[s.status] += 1
    picked = picked[:8]
    res = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for s in picked:
        runs = res.get(s.id, [])
        while len(runs) < N:
            try:
                r = evaluator.evaluate(s)
            except llm.LLMUnavailable as e:
                print("  대기 후 재시도:", str(e)[:60])
                time.sleep(65)
                continue
            cm = r["llm"].get("critical_moment")
            runs.append({"verification": r["breakdown"]["verification"], "total": r["total"], "grade": r["grade"],
                         "rule70": r["breakdown"]["protection"] + r["breakdown"]["awareness"] + r["breakdown"]["speed"],
                         "critical_turn": cm["turn"] if cm else None})
            res[s.id] = runs
            OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{s.id} {s.status} run{len(runs)}: LLM {runs[-1]['verification']} / 총점 {runs[-1]['total']} {runs[-1]['grade']}")
            time.sleep(4)

    rows = []
    for sid, runs in res.items():
        v = [x["verification"] for x in runs]
        t = [x["total"] for x in runs]
        g = Counter(x["grade"] for x in runs).most_common(1)[0][1] / len(runs)
        c = Counter(x["critical_turn"] for x in runs).most_common(1)[0][1] / len(runs)
        rows.append({"id": sid, "n": len(runs), "llm_mean": round(stats.mean(v), 1),
                     "llm_sd": round(stats.pstdev(v), 2), "llm_range": max(v) - min(v),
                     "total_sd": round(stats.pstdev(t), 2), "grade_agree": round(g, 2), "critical_agree": round(c, 2),
                     "rule70_constant": len({x["rule70"] for x in runs}) == 1})
    summary = {
        "sessions": len(rows), "runs_each": N,
        "mean_llm_sd": round(stats.mean(r["llm_sd"] for r in rows), 2),
        "max_llm_range": max(r["llm_range"] for r in rows),
        "mean_total_sd": round(stats.mean(r["total_sd"] for r in rows), 2),
        "grade_agreement": round(stats.mean(r["grade_agree"] for r in rows), 3),
        "critical_turn_agreement": round(stats.mean(r["critical_agree"] for r in rows), 3),
        "rule70_always_constant": all(r["rule70_constant"] for r in rows),
        "per_session": rows,
    }
    (config.EVAL_DIR / "judge_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    L = ["# LLM 채점 일관성 (같은 대화를 반복 채점)", "",
         f"- 대화 {summary['sessions']}개 × {N}회 채점",
         f"- LLM 채점(0~30점) 평균 표준편차: **{summary['mean_llm_sd']}점**, 최대 범위 {summary['max_llm_range']}점",
         f"- 총점(100점) 평균 표준편차: **{summary['mean_total_sd']}점**",
         f"- 등급 일치율: **{summary['grade_agreement'] * 100:.0f}%** / 결정적 순간 일치율: {summary['critical_turn_agreement'] * 100:.0f}%",
         f"- 규칙 기반 70점은 매번 동일: {summary['rule70_always_constant']}", "",
         "| 세션 | 회차 | LLM 평균 | LLM 표준편차 | LLM 범위 | 총점 표준편차 | 등급 일치 |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['n']} | {r['llm_mean']} | {r['llm_sd']} | {r['llm_range']} | {r['total_sd']} | {r['grade_agree']:.2f} |")
    (config.EVAL_DIR / "REPORT_judge.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_session"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
