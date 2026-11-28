"""모델별 무료 한도 상태 확인 (모델당 1회 짧은 호출)."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import llm  # noqa: E402

for m in ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash"]:
    try:
        llm.client().models.generate_content(model=m, contents="hi", config={"max_output_tokens": 5})
        print(f"{m:24s} OK")
    except Exception as e:  # noqa: BLE001
        s = str(e)
        quotas = sorted(set(re.findall(r"quotaId': '([^']+)'", s)))
        retry = re.findall(r"retry in ([\dhms.]+)", s)
        print(f"{m:24s} {s[:28]} | {quotas} | 재시도 가능: {retry[:1]}")
