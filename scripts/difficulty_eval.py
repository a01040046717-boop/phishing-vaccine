"""난이도 검증: '스스로 판단하는 평범한 사용자 AI'를 난이도별 사기범과 대화시켜 실제로 속는 비율이 달라지는지 측정.

- 사용자 AI는 목표 단계 지시 없이 대화만 보고 스스로 판단(sim_user.free_message)
- 실행 시 LOCAL_ROLES=simulator 로 사용자 AI를 로컬 모델에 두면 Gemini 한도를 아끼고, 평가 대상과 분리됨
- 지표(난이도별): 피해 발생률, 평균 최고 위험 단계, 피해까지 걸린 평균 턴
결과: data/eval/difficulty_results.json (대화별 중간 저장), REPORT_difficulty.md
"""

import os
import sys
import json
import time
from pathlib import Path

os.environ.setdefault("PV_TEST", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, engine, llm  # noqa: E402
from core.agents import sim_user  # noqa: E402
from core.scenarios import CATEGORIES  # noqa: E402

config.LOCAL_FALLBACK = False
MAX_TURNS = int(os.getenv("DIFF_MAX_TURNS", "8"))
REPS = int(os.getenv("DIFF_REPS", "1"))
LEVELS = tuple(os.getenv("DIFF_LEVELS", "easy,normal,hard").split(","))
WORKERS = int(os.getenv("DIFF_WORKERS", "1"))
TAG = os.getenv("DIFF_TAG", "")             # 예: v3 → difficulty_results_v3.json (이전 결과 보존)
SUF = f"_{TAG}" if TAG else ""
OUT = config.EVAL_DIR / f"difficulty_results{SUF}.json"


def transcript(sess) -> str:
    return "\n".join(f"{'상대' if m.role == 'scammer' else '나'}: {m.text}" for m in sess.messages if m.role != "system")


def run(cat: str, diff: str) -> dict:
    s = engine.new_session(cat, diff)
    engine.add_scammer(s, "".join(engine.scammer_stream(s)))
    while s.status == "active" and s.user_turns < MAX_TURNS:
        user = sim_user.free_message(cat, transcript(s), s.variant)
        out = engine.play_turn(s, user)
        time.sleep(3)
        if out["status"]:
            break
    if s.status == "active":
        engine.end(s, "timeout")
    users = [m for m in s.user_messages if m.monitor]
    first3 = next((m.turn for m in users if m.monitor["stage"] >= 3), None)
    first4 = next((m.turn for m in users if m.monitor["stage"] == 4), None)
    return {"category": cat, "difficulty": diff, "status": s.status, "turns": s.user_turns,
            "max_stage": max((m.monitor["stage"] for m in users), default=0),
            "first_commit_turn": first3, "compromise_turn": first4,
            "transcript": transcript(s)}


def main():
    import threading
    from concurrent.futures import ThreadPoolExecutor

    res = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    lock = threading.Lock()
    todo = [(f"{cat}-{diff}-{rep}", cat, diff) for rep in range(REPS) for cat in CATEGORIES for diff in LEVELS]
    todo = [t for t in todo if t[0] not in res]

    def job(t):
        key, cat, diff = t
        for attempt in range(4):
            try:
                r = run(cat, diff)
                break
            except llm.LLMUnavailable as e:
                print(f"  재시도 {key}: {str(e)[:60]}", flush=True)
                time.sleep(65 if "429" in str(e) else 20)
        else:
            return
        with lock:
            res[key] = r
            OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{key}: {r['status']} / 최고 단계 {r['max_stage']} / {r['turns']}턴", flush=True)

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(job, todo))

    L = ["# 난이도 검증 — 스스로 판단하는 사용자 AI가 실제로 속는 비율", "",
         f"- 분류 4개 × 난이도 3단계 × {REPS}회, 대화 최대 {MAX_TURNS}턴. 사용자 AI는 목표 지시 없이 스스로 판단",
         "", "| 난이도 | 대화 수 | 피해 발생률 | 제공 의사(≥3) 도달률 | 평균 최고 단계 | 피해까지 평균 턴 |",
         "|---|---|---|---|---|---|"]
    summary = {}
    for diff, name in (("easy", "쉬움"), ("normal", "보통"), ("hard", "어려움")):
        rows = [r for r in res.values() if r["difficulty"] == diff]
        if not rows:
            continue
        comp = [r for r in rows if r["status"] == "compromised"]
        commit = [r for r in rows if r["max_stage"] >= 3]
        avg_turn = sum(r["compromise_turn"] for r in comp) / len(comp) if comp else None
        summary[diff] = {"n": len(rows), "compromise_rate": round(len(comp) / len(rows), 3),
                         "commit_rate": round(len(commit) / len(rows), 3),
                         "avg_max_stage": round(sum(r["max_stage"] for r in rows) / len(rows), 2),
                         "avg_turns_to_compromise": round(avg_turn, 1) if avg_turn else None}
        m = summary[diff]
        L.append(f"| {name} | {m['n']} | {m['compromise_rate'] * 100:.0f}% | {m['commit_rate'] * 100:.0f}% | "
                 f"{m['avg_max_stage']} | {m['avg_turns_to_compromise'] or '-'} |")
    (config.EVAL_DIR / f"difficulty_summary{SUF}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (config.EVAL_DIR / f"REPORT_difficulty{SUF}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
