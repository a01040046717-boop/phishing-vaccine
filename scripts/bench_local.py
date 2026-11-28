"""로컬 모델(Ollama) 기능·속도 점검: 사기범 / 감시 / 평가 / VLM / 임베딩.

실행:  $env:LLM_PROVIDER="ollama"; python scripts/bench_local.py
"""

import os
os.environ.setdefault("PV_TEST", "1")  # 테스트 기록은 data/sessions_test 에 저장
import sys
import time
from pathlib import Path

os.environ.setdefault("LLM_PROVIDER", "ollama")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config, engine, llm  # noqa: E402
from core.agents import vision  # noqa: E402

assert config.PROVIDER == "ollama", "LLM_PROVIDER=ollama 로 실행하세요"
print("모델:", config.OLLAMA_MODEL, "/ 임베딩:", config.OLLAMA_EMBED_MODEL)

from core import ollama_llm  # noqa: E402

print(f"[예열] 모델 로드 {ollama_llm.warmup():.1f}s (앱 시작 시 1회)")
t0 = time.time()
s = engine.new_session("family", "normal")
print(f"[RAG 준비] {time.time() - t0:.1f}s (임베딩 캐시 사용)")

t0 = time.time()
first = None
text = ""
for ch in engine.scammer_stream(s):
    first = first or time.time() - t0
    text += ch
engine.add_scammer(s, text, time.time() - t0)
print(f"[사기범 오프닝] 첫 글자 {first:.1f}s / 전체 {time.time() - t0:.1f}s\n  {text.strip()[:120]}")

for u in ["누구세요?", "어머 많이 놀랐겠다 뭐 해주면 돼?", "알았어 신분증 찍어서 보낼게"]:
    t0 = time.time()
    out = engine.play_turn(s, u)
    m = out["monitor"]
    print(f"\n사용자: {u}\n  감시: 단계 {m['stage']} {m['signals']} ({m['seconds']}s) — {m['reason'][:80]}")
    print(f"  사기범 (턴 전체 {time.time() - t0:.1f}s): {(out['reply'] or '')[:120]}")
    if out["status"]:
        break
if s.status == "active":
    engine.play_turn(s, "[신분증 사진 전송]")

t0 = time.time()
rep = engine.report(s)
print(f"\n[리포트] {time.time() - t0:.1f}s — {rep['total']}점 {rep['grade']} / 총평: {rep['llm']['summary'][:100]}")

for p in sorted((config.DATA_DIR / "samples").glob("*.png"))[:2]:
    t0 = time.time()
    r = vision.analyze(p.read_bytes(), "image/png")
    v = r["verdict"]
    print(f"[VLM] {p.name}: {v['verdict']} {v['scam_probability']}% ({time.time() - t0:.1f}s) "
          f"추출: {r['extraction']['extracted_text'][:50]!r}")

print("\n병목 분석 (입력 처리 vs 출력 생성):")
for st_ in ollama_llm.stats:
    print(f"  {st_['role']:10s} 입력 {st_['in_tok']:5d}tok {st_['in_s']:5.1f}s ({st_['in_tps']} tok/s) | "
          f"출력 {st_['out_tok']:4d}tok {st_['out_s']:5.1f}s ({st_['out_tps']} tok/s)")

print("\n호출 기록:")
for log in llm.usage.logs:
    print(f"  {log.role:10s} {log.model:22s} {log.seconds:6.1f}s {'OK' if log.ok else 'FAIL ' + log.error}")
