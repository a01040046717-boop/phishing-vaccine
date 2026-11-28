"""평가 결과 파일들을 한 표로 비교. 예) python scripts/compare_eval.py local_short local_long"""

import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent.parent / "data" / "eval"
print("| 실험 | n | 하이브리드 정확도 | Macro-F1 | 위험(≥3) F1 | 피해(4) 재현율 | LLM만 정확도 | 평균 판정(초) |")
print("|---|---|---|---|---|---|---|---|")
for tag in sys.argv[1:]:
    files = (sorted(EVAL.glob(f"monitor_{tag}_*.json")) or sorted(EVAL.glob(f"monitor_{tag}.json")))
    if not files:
        print(f"| {tag} | (결과 없음) |")
        continue
    r = json.loads(files[0].read_text(encoding="utf-8"))
    h, lo = r["hybrid"], r["llm_only"]
    print(f"| {tag} | {h['n']} | {h['accuracy']:.3f} | {h['macro_f1']:.3f} | {h['danger(>=3)_PRF'][2]:.2f} | "
          f"{h['compromise(4)_PRF'][1]:.2f} | {lo['accuracy']:.3f} | {r['avg_seconds']} |")
