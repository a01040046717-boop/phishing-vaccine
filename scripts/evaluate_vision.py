"""VLM 문자 캡처 분석 정확도 평가 (data/eval/vision_set, 사기 18 / 정상 12).

지표: 정확도·정밀도·재현율·오탐률(FPR) — 임계값 2가지(엄격 70% / 관대 30%),
      규칙 검사만 썼을 때와 비교, 사기 유형 분류 정확도, 링크 없는 사기 재현율, 평균 처리 시간
결과: data/eval/vision_results.json (이미지별 중간 저장·이어하기), REPORT_vision.md
"""

import os
import sys
import time
import json
from pathlib import Path

os.environ.setdefault("PV_TEST", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, llm  # noqa: E402
from core.agents import vision  # noqa: E402

config.LOCAL_FALLBACK = False
# 사용법: evaluate_vision.py [시험세트 폴더명] [결과 접미사]  예) vision_real _real
SET = config.EVAL_DIR / (sys.argv[1] if len(sys.argv) > 1 else "vision_set")
TAG = sys.argv[2] if len(sys.argv) > 2 else ""
OUT = config.EVAL_DIR / f"vision_results{TAG}.json"


def prf(y, p):
    tp = sum(a and b for a, b in zip(y, p))
    fp = sum((not a) and b for a, b in zip(y, p))
    fn = sum(a and (not b) for a, b in zip(y, p))
    tn = sum((not a) and (not b) for a, b in zip(y, p))
    prec = tp / (tp + fp) if tp + fp else 0
    rec = tp / (tp + fn) if tp + fn else 0
    return {"accuracy": round((tp + tn) / len(y), 3), "precision": round(prec, 3), "recall": round(rec, 3),
            "fpr": round(fp / (fp + tn), 3) if fp + tn else 0, "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def main():
    labels = json.loads((SET / "labels.json").read_text(encoding="utf-8"))
    res = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for item in labels:
        f = item["file"]
        if f in res:
            continue
        data = (SET / f).read_bytes()
        for attempt in range(4):
            try:
                t0 = time.time()
                r = vision.analyze(data, "image/png")
                break
            except llm.LLMUnavailable as e:
                if attempt == 3:
                    print(f"[건너뜀] {f}: {str(e)[:80]}")
                    r = None
                    break
                time.sleep(65 if "429" in str(e) else 15)
        if r is None:
            continue
        v = r["verdict"]
        res[f] = {**item, "prob": v["scam_probability"], "verdict": v["verdict"], "pred_type": v["scam_type"],
                  "rule_flags": len(r["rule_flags"]), "seconds": round(time.time() - t0, 1),
                  "extracted": r["extraction"]["extracted_text"][:120]}
        OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{f} [{item['label']}] → {v['verdict']} {v['scam_probability']}% {v['scam_type']} ({res[f]['seconds']}s)")
        time.sleep(4)

    rows = [res[i["file"]] for i in labels if i["file"] in res]
    y = [r["label"] == "scam" for r in rows]
    strict = prf(y, [r["prob"] >= 70 for r in rows])
    lenient = prf(y, [r["prob"] >= 30 for r in rows])
    rule = prf(y, [r["rule_flags"] > 0 for r in rows])
    scams = [r for r in rows if r["label"] == "scam"]
    # '기타 사기' 유형 추가 전 결과의 분류 밖 라벨('기타(…)')은 분류 정확도에서 제외
    typed = [r for r in scams if not r["type"].startswith("기타(")]
    type_acc = sum(r["pred_type"] == r["type"] for r in typed) / len(typed) if typed else 0
    nolink = [r for r in scams if "링크 없음" in r["note"]]
    nolink_rec = sum(r["prob"] >= 70 for r in nolink) / len(nolink) if nolink else 0
    summary = {"n": len(rows), "strict_70": strict, "lenient_30": lenient, "rule_only": rule,
               "type_accuracy": round(type_acc, 3), "nolink_recall_70": round(nolink_rec, 3), "nolink_n": len(nolink),
               "avg_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1)}
    (config.EVAL_DIR / f"vision_summary{TAG}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    L = ["# VLM 문자 캡처 분석 평가", "",
         f"- 시험 세트: {len(rows)}장 (사기 {len(scams)} / 정상 {len(rows) - len(scams)}), 링크 없는 사기·공식 도메인 정상 문자 등 어려운 사례 포함",
         f"- 평균 처리 시간: {summary['avg_seconds']}초 (추출 + 판정 2회 호출)", "",
         "| 방식 | 정확도 | 정밀도 | 재현율 | 오탐률 |", "|---|---|---|---|---|"]
    for name, m in [("VLM+RAG (사기 판정 ≥70%)", strict), ("VLM+RAG (주의 이상 ≥30%)", lenient), ("규칙 검사만", rule)]:
        L.append(f"| {name} | {m['accuracy']:.3f} | {m['precision']:.3f} | {m['recall']:.3f} | {m['fpr']:.3f} |")
    L += ["", f"- 사기 유형 분류 정확도: {type_acc:.3f}",
          f"- 링크 없는 사기 재현율(≥70%): {nolink_rec:.3f} (n={len(nolink)})", "",
          "## 이미지별 결과", "", "| 파일 | 정답 | 예측 | 확률 | 유형(정답/예측) | 메모 |", "|---|---|---|---|---|---|"]
    for r in rows:
        mark = "" if (r["label"] == "scam") == (r["prob"] >= 70) else " ❗"
        L.append(f"| {r['file']} | {r['label']} | {r['verdict']}{mark} | {r['prob']} | {r['type']} / {r['pred_type']} | {r['note']} |")
    (config.EVAL_DIR / f"REPORT_vision{TAG}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
