"""예시 이미지로 VLM 분석 파이프라인 검증."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.agents import vision  # noqa: E402

for p in sorted(Path("data/samples").glob("*.png")):
    t = time.time()
    r = vision.analyze(p.read_bytes(), "image/png")
    v = r["verdict"]
    print(f"{p.name}: {v['verdict']} {v['scam_probability']}% [{v['scam_type']}] ({time.time() - t:.1f}s)")
    print("   추출 발신자:", r["extraction"]["sender"], "| URL:", r["extraction"]["urls"])
    print("   규칙:", r["rule_flags"])
    print("   신호:", [f["signal_id"] for f in v["red_flags"]])
