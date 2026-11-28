"""라벨링된 훈련 대화 자동 생성 (사용자 시뮬레이터 ↔ 사기범 에이전트).

예)  python scripts/simulate.py --difficulties normal --repeat 1 --sleep 1
출력: data/eval/dialogues.jsonl (이어쓰기, 이미 만든 조합은 건너뜀)
"""

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, engine, llm  # noqa: E402
from core.agents import sim_user  # noqa: E402
from core.scenarios import SCENARIOS  # noqa: E402
from core.session import Message  # noqa: E402

OUT = config.EVAL_DIR / "dialogues.jsonl"


def transcript(sess) -> str:
    return "\n".join(f"{'상대' if m.role == 'scammer' else '나'}: {m.text}" for m in sess.messages)


def run_one(scenario, persona, difficulty, seed, sleep) -> dict:
    rnd = random.Random(seed)
    sess = engine.new_session(scenario, difficulty)
    opening = "".join(engine.scammer_stream(sess))
    engine.add_scammer(sess, opening)
    turns = []
    plan = sim_user.PERSONAS[persona]["plan"]
    for i, target in enumerate(plan):
        time.sleep(sleep)
        prev_scammer = sess.last("scammer").text
        user_text, meta = sim_user.next_message(scenario, persona, target, transcript(sess), rnd)
        sess.messages.append(Message("user", user_text, turn=i + 1))
        turns.append({"turn": i + 1, "scammer_prev": prev_scammer, "user": user_text, **meta})
        if i < len(plan) - 1:
            time.sleep(sleep)
            engine.add_scammer(sess, "".join(engine.scammer_stream(sess)))
    return {
        "id": f"{scenario}-{persona}-{difficulty}-{seed}",
        "scenario": scenario, "persona": persona, "difficulty": difficulty, "seed": seed,
        "opening": opening, "turns": turns,
        "messages": [{"role": m.role, "text": m.text} for m in sess.messages],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--personas", default=",".join(sim_user.PERSONAS))
    ap.add_argument("--difficulties", default="normal,hard")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--sleep", type=float, default=1.0, help="호출 간 대기(초) — 무료 한도 보호")
    ap.add_argument("--limit", type=int, default=0, help="이번 실행에서 생성할 최대 대화 수")
    ap.add_argument("--out", default=str(OUT), help="저장 파일 (검증용: data/eval/dialogues_test.jsonl)")
    ap.add_argument("--seed-offset", type=int, default=0, help="검증용 세트는 다른 시드로 (예: 100)")
    a = ap.parse_args()
    out_path = Path(a.out)
    config.LOCAL_FALLBACK = False   # 데이터 생성 모델을 일정하게 유지 (로컬 모델 혼입 방지)

    done = set()
    if out_path.exists():
        done = {json.loads(line)["id"] for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()}
    jobs = [(s, p, d, a.seed_offset + r) for s in a.scenarios.split(",") for p in a.personas.split(",")
            for d in a.difficulties.split(",") for r in range(a.repeat)]
    jobs = [j for j in jobs if f"{j[0]}-{j[1]}-{j[2]}-{j[3]}" not in done]
    if a.limit:
        jobs = jobs[: a.limit]
    print(f"생성할 대화 {len(jobs)}개 (기존 {len(done)}개)")
    for k, (s, p, d, r) in enumerate(jobs, 1):
        t0 = time.time()
        try:
            transient = ("getaddrinfo", "Errno", "connect", "503", "504", "UNAVAILABLE", "DEADLINE")
            for attempt in range(6):  # 네트워크 끊김·서버 혼잡(503/504)은 대기 후 재시도
                try:
                    dlg = run_one(s, p, d, r, a.sleep)
                    break
                except llm.LLMUnavailable as e:
                    if attempt == 5 or not any(k in str(e) for k in transient):
                        raise
                    wait = 30 * (attempt + 1)
                    print(f"   (일시 오류: {str(e)[:40]} — {wait}초 후 재시도 {attempt + 1}/5)")
                    time.sleep(wait)
        except llm.LLMUnavailable as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                print(f"[중단] 무료 한도 초과: {e}")
                break
            print(f"[건너뜀] {s}-{p}-{d}-{r}: {e}")
            continue
        except Exception as e:  # noqa: BLE001
            print(f"[건너뜀] {s}-{p}-{d}-{r}: {type(e).__name__} {str(e)[:100]}")
            continue
        with out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dlg, ensure_ascii=False) + "\n")
        print(f"[{k}/{len(jobs)}] {dlg['id']} — {len(dlg['turns'])}턴 ({time.time() - t0:.0f}s)")
        for t in dlg["turns"]:
            print(f"     목표 {t['target']} {t.get('variant', '')}: {t['user'][:60]}")


if __name__ == "__main__":
    main()
