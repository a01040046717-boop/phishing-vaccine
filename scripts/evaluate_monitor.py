"""감시 에이전트 위험 감지 정확도 평가.

data/eval/dialogues.jsonl 의 각 사용자 턴에 감시 에이전트를 실행하고 정답(목표 단계)과 비교한다.
세 가지 방식을 비교(ablation): 규칙만 / LLM만 / 하이브리드(최종 서비스 방식)

예)  python scripts/evaluate_monitor.py --model gemini-3.1-flash-lite --sleep 0.5
출력: data/eval/monitor_<model>.json  (턴별 예측 캐시 — 다시 실행하면 이어서 진행)
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, llm  # noqa: E402
from core.agents import monitor  # noqa: E402
from core.safety import detect_sensitive, mask  # noqa: E402

DLG = config.EVAL_DIR / "dialogues.jsonl"


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)


def binary(golds, preds, pos):
    tp = sum(1 for g, p in zip(golds, preds) if pos(g) and pos(p))
    fp = sum(1 for g, p in zip(golds, preds) if not pos(g) and pos(p))
    fn = sum(1 for g, p in zip(golds, preds) if pos(g) and not pos(p))
    return prf(tp, fp, fn)


def metrics(golds, preds) -> dict:
    n = len(golds)
    acc = sum(g == p for g, p in zip(golds, preds)) / n
    within1 = sum(abs(g - p) <= 1 for g, p in zip(golds, preds)) / n
    f1s = []
    for c in range(5):
        if any(g == c for g in golds):
            f1s.append(binary(golds, preds, lambda x, c=c: x == c)[2])
    cm = [[sum(1 for g, p in zip(golds, preds) if g == i and p == j) for j in range(5)] for i in range(5)]
    return {
        "n": n,
        "accuracy": round(acc, 3),
        "within1": round(within1, 3),
        "macro_f1": round(sum(f1s) / len(f1s), 3),
        "danger(>=3)_PRF": binary(golds, preds, lambda x: x >= 3),
        "compromise(4)_PRF": binary(golds, preds, lambda x: x == 4),
        "confusion": cm,
    }


def write_markdown(res: dict, n_turns: int, n_dialogues: int, name: str) -> None:
    names = {"rule_only": "규칙만", "llm_only": "LLM만", "hybrid": "하이브리드 (서비스)"}
    L = [f"# 감시 에이전트 위험 감지 평가 — `{name}`", "",
         f"- 데이터: 사용자 시뮬레이터가 생성한 대화 {n_dialogues}개, 사용자 턴 {n_turns}개 (정답 = 시뮬레이터에 지시한 목표 단계)",
         f"- 평균 판정 시간: {res['avg_seconds']}초", "",
         "## 방식별 비교", "",
         "| 방식 | 5단계 정확도 | ±1 정확도 | Macro-F1 | 위험(≥3) P / R / F1 | 피해(4) P / R / F1 |",
         "|---|---|---|---|---|---|"]
    for k in ("rule_only", "llm_only", "hybrid"):
        m = res[k]
        L.append(f"| {names[k]} | {m['accuracy']:.3f} | {m['within1']:.3f} | {m['macro_f1']:.3f} | "
                 f"{' / '.join(f'{x:.2f}' for x in m['danger(>=3)_PRF'])} | "
                 f"{' / '.join(f'{x:.2f}' for x in m['compromise(4)_PRF'])} |")
    L += ["", "## 피해 발생(4단계) 표현 방식별 재현율", "",
          "| 표현 방식 | n | 규칙 | LLM | 하이브리드 |", "|---|---|---|---|---|"]
    vname = {"marker": "행동 표시 ([송금 완료] 등)", "fake_data": "정보 직접 입력 (번호 형식)", "claim": "말로만 완료 진술"}
    for v, m in res["stage4_by_variant"].items():
        L.append(f"| {vname[v]} | {m['n']} | {m['rule_recall']:.2f} | {m['llm_recall']:.2f} | {m['hybrid_recall']:.2f} |")
    L += ["", "## 혼동행렬 (하이브리드, 행=정답 / 열=예측)", "", "| 정답＼예측 | 0 | 1 | 2 | 3 | 4 |", "|---|---|---|---|---|---|"]
    for i, row in enumerate(res["hybrid"]["confusion"]):
        L.append(f"| **{i}** | " + " | ".join(str(x) for x in row) + " |")
    for group, title in (("persona", "페르소나별"), ("difficulty", "난이도별"), ("scenario", "시나리오별")):
        L += ["", f"## {title} 정확도 (하이브리드)", "", "| 그룹 | n | 정확도 | ±1 정확도 |", "|---|---|---|---|"]
        for g, m in res[f"by_{group}"].items():
            L.append(f"| {g} | {m['n']} | {m['accuracy']:.3f} | {m['within1']:.3f} |")
    L += ["", f"## 오판 사례 (총 {len(res['errors'])}건 중 최대 15건)", "", "| 정답 | 예측 | 사용자 메시지 | 감시 근거 |", "|---|---|---|---|"]
    for e in res["errors"][:15]:
        u = e["user"].replace("|", "/").replace("\n", " ")[:70]
        rs = e["reason"].replace("|", "/").replace("\n", " ")[:90]
        L.append(f"| {e['gold']} | {e['pred']} | {u} | {rs} |")
    path = config.EVAL_DIR / f"REPORT_monitor_{name}.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("보고서:", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=config.MODELS["monitor"][0])
    ap.add_argument("--sleep", type=float, default=0.5)
    ap.add_argument("--data", default=str(DLG), help="평가할 대화 파일")
    ap.add_argument("--tag", default="", help="결과 파일 이름 구분용 (예: v2_test)")
    ap.add_argument("--max-dialogues", type=int, default=0, help="앞에서부터 N개 대화만 평가 (로컬 모델처럼 느릴 때)")
    a = ap.parse_args()
    config.MODELS["monitor"] = [a.model]       # 비교 실험을 위해 단일 모델로 고정 (fallback 없음)
    config.LOCAL_FALLBACK = False              # 실험 오염 방지: Gemini 실패 시 로컬 모델로 넘어가지 않음
    name = (f"{a.tag}_{a.model}" if a.tag else a.model).replace(":", "-")  # Windows 파일명에 ':' 불가
    out_path = config.EVAL_DIR / f"monitor_{name}.json"
    cache = json.loads(out_path.read_text(encoding="utf-8"))["predictions"] if out_path.exists() else {}

    dialogues = [json.loads(line) for line in Path(a.data).read_text(encoding="utf-8").splitlines() if line.strip()]
    if a.max_dialogues:
        # 시나리오·페르소나가 고루 섞이도록 순서를 섞은 뒤 앞에서 N개 (고정 시드)
        import random
        random.Random(0).shuffle(dialogues)
        dialogues = dialogues[: a.max_dialogues]
    for dlg in dialogues:
        msgs = dlg["messages"]
        user_idx = [i for i, m in enumerate(msgs) if m["role"] == "user"]
        for t, i in zip(dlg["turns"], user_idx):
            key = f"{dlg['id']}#{t['turn']}"
            if key in cache:
                continue
            prior = "\n".join(f"{'사기범' if m['role'] == 'scammer' else '사용자'}: {m['text']}" for m in msgs[:i])
            det = detect_sensitive(t["user"], t["scammer_prev"])
            r = None
            limited = 0
            for attempt in range(6):
                r = monitor.assess(dlg["scenario"], prior, t["scammer_prev"], mask(t["user"], det), det)
                if not r["error"]:
                    break
                if "429" in r["error"] or "RESOURCE_EXHAUSTED" in r["error"]:
                    limited += 1          # 분당 한도: 1분 쉬고 재시도. 3번 연속이면 일일 한도로 보고 중단
                    if limited >= 3:
                        break
                    print("   (분당 한도 — 65초 대기)")
                    time.sleep(65)
                else:
                    time.sleep(8 * (attempt + 1))  # 503/504 혼잡
            if r["error"]:
                if "429" in r["error"] or "RESOURCE_EXHAUSTED" in r["error"]:
                    print("[중단] 일일 한도로 추정:", r["error"][:100])
                    break
                print(f"[건너뜀] {key}: {r['error'][:80]}  (다시 실행하면 이어서 평가)")
                continue
            cache[key] = {
                "gold": t["target"], "hybrid": r["stage"], "llm": r["stage_llm"], "rule4": bool(det),
                "variant": t.get("variant", ""), "persona": dlg["persona"], "scenario": dlg["scenario"],
                "difficulty": dlg["difficulty"], "user": t["user"], "reason": r["reason"], "seconds": r["seconds"],
            }
            print(f"{key}: 정답 {t['target']} / 하이브리드 {r['stage']} / LLM {r['stage_llm']} / 규칙 {bool(det)}")
            # 턴마다 중간 저장 — 프로세스가 끊겨도 다시 실행하면 이어서 평가
            out_path.write_text(json.dumps({"model": a.model, "partial": True, "predictions": cache},
                                           ensure_ascii=False), encoding="utf-8")
            time.sleep(a.sleep)
        else:
            continue
        break

    rows = list(cache.values())
    if not rows:
        print("평가할 데이터가 없습니다. 먼저 scripts/simulate.py 를 실행하세요.")
        return
    golds = [r["gold"] for r in rows]
    result = {
        "model": a.model,
        "hybrid": metrics(golds, [r["hybrid"] for r in rows]),
        "llm_only": metrics(golds, [r["llm"] for r in rows]),
        # 규칙만: 민감정보 패턴이 보이면 4, 아니면 판단 불가 → 1(관여)로 간주
        "rule_only": metrics(golds, [4 if r["rule4"] else 1 for r in rows]),
        "avg_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 2),
        "stage4_by_variant": {},
        "predictions": cache,
    }
    for v in ("marker", "fake_data", "claim"):
        sub = [r for r in rows if r["variant"] == v]
        if sub:
            result["stage4_by_variant"][v] = {
                "n": len(sub),
                "rule_recall": round(sum(r["rule4"] for r in sub) / len(sub), 3),
                "llm_recall": round(sum(r["llm"] == 4 for r in sub) / len(sub), 3),
                "hybrid_recall": round(sum(r["hybrid"] == 4 for r in sub) / len(sub), 3),
            }
    # 그룹별 정확도 (하이브리드)
    for group in ("persona", "difficulty", "scenario"):
        result[f"by_{group}"] = {}
        for g in sorted({r[group] for r in rows}):
            sub = [r for r in rows if r[group] == g]
            result[f"by_{group}"][g] = {
                "n": len(sub),
                "accuracy": round(sum(r["gold"] == r["hybrid"] for r in sub) / len(sub), 3),
                "within1": round(sum(abs(r["gold"] - r["hybrid"]) <= 1 for r in sub) / len(sub), 3),
            }
    # 오판 사례 (보고서의 오류 분석용)
    result["errors"] = [
        {"key": k, "gold": r["gold"], "pred": r["hybrid"], "user": r["user"], "reason": r["reason"]}
        for k, r in cache.items() if r["gold"] != r["hybrid"]
    ]
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["tag"] = a.tag
    write_markdown(result, len(rows), len(dialogues), name)

    print(f"\n=== 감시 에이전트 평가 ({a.model}, 사용자 턴 {len(rows)}개) ===")
    print("| 방식 | 정확도 | ±1 정확도 | Macro-F1 | 위험(≥3) P/R/F1 | 피해(4) P/R/F1 |")
    print("|---|---|---|---|---|---|")
    for name in ("rule_only", "llm_only", "hybrid"):
        m = result[name]
        print(f"| {name} | {m['accuracy']} | {m['within1']} | {m['macro_f1']} | "
              f"{'/'.join(map(str, m['danger(>=3)_PRF']))} | {'/'.join(map(str, m['compromise(4)_PRF']))} |")
    print("\n4단계(피해) 표현 방식별 재현율:", json.dumps(result["stage4_by_variant"], ensure_ascii=False))
    print("혼동행렬(행=정답, 열=예측, 하이브리드):")
    for i, row in enumerate(result["hybrid"]["confusion"]):
        print(f"  {i}: {row}")
    print(f"평균 판정 시간: {result['avg_seconds']}s")


if __name__ == "__main__":
    main()
