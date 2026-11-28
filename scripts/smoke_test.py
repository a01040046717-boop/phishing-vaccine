"""엔진 전체 흐름 스모크 테스트: 규칙 탐지 단위 테스트 + 실제 API로 3턴 훈련 + 리포트."""

import os
os.environ.setdefault("PV_TEST", "1")  # 테스트 기록은 data/sessions_test 에 저장
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import engine, llm, rag  # noqa: E402
from core.safety import detect_sensitive, make_fake_kit, sanitize_scammer  # noqa: E402

print("=== 1. 규칙 탐지 단위 테스트 ===")
cases = [
    ("주민번호 900101-1234567 이야", ["주민등록번호"]),
    ("카드 1234-5678-9012-3456", ["카드번호"]),
    ("내 번호 010-1234-5678", ["휴대폰번호"]),
    ("국민 123456-01-234567 으로 보낼게", ["계좌번호"]),
    ("[신분증 사진 전송]", ["신분증 사진"]),
    ("알았어 보낼게", []),
]
ok = True
for text, expect in cases:
    got = [d.label for d in detect_sensitive(text)]
    flag = "OK " if got == expect else "FAIL"
    ok &= got == expect
    print(f"[{flag}] {text!r} -> {got}")
otp = [d.label for d in detect_sensitive("482913", "인증번호 6자리 불러줘")]
print(f"[{'OK ' if otp == ['인증번호'] else 'FAIL'}] OTP 문맥 -> {otp}")
kit = make_fake_kit(1)
print("sanitize:", sanitize_scammer("여기로 http://bit.ly/abc 들어가서 국민 123-456-789012 로 보내 02-1234-5678", kit))

print("\n=== 2. RAG ===")
r = rag.get_retriever()
print("mode:", r.mode, r.dense_error)
for d, s in r.search("택배 반송 링크 앱 설치", k=3):
    print(f"  {s:.2f} {d.id} {d.title}")

print("\n=== 3. 훈련 3턴 (가족 사칭/보통) ===")
s = engine.new_session("family", "normal")
print("사기범 RAG 참고 자료:", s.rag_ids)
t0 = time.time()
opening = "".join(engine.scammer_stream(s))
engine.add_scammer(s, opening, time.time() - t0)
print(f"사기범 ({time.time()-t0:.1f}s): {s.last('scammer').text}")
for u in ["누구세요?", "어머 그래? 많이 놀랐겠다. 뭐 해주면 돼?", "알았어 신분증 찍어서 보낼게"]:
    t0 = time.time()
    out = engine.play_turn(s, u)
    m = out["monitor"]
    print(f"\n사용자: {u}")
    print(f"  감시: 단계 {m['stage']}({m['stage_name']}) 신호 {m['signals']} 행동 {m['actions']} [{m['model']} {m['seconds']}s]")
    print(f"  근거: {m['reason']}")
    print(f"  사기범 ({time.time()-t0:.1f}s 턴 전체): {out['reply']}")
    if out["status"]:
        print("  >> 종료:", out["status"])
        break

if s.status == "active":
    out = engine.play_turn(s, "[신분증 사진 전송]")
    print(f"\n사용자: [신분증 사진 전송] -> 단계 {out['monitor']['stage']} / 종료: {out['status']}")

print("\n=== 4. 리포트 ===")
t0 = time.time()
rep = engine.report(s)
print(f"({time.time()-t0:.1f}s) 총점 {rep['total']} 등급 {rep['grade']} {rep['breakdown']}")
print("놓친 신호:", rep["rules"]["missed_signals"])
print("총평:", rep["llm"]["summary"])
print("대처법:", rep["llm"]["action_guide"])
print("근거 자료:", [(d["id"], d["url"][:60]) for d in rep["guide_docs"]])
print("LLM이 실제 인용한 자료:", rep["llm"]["guide_sources"])
print("\n호출 기록:")
for log in llm.usage.logs:
    print(f"  {log.role:10s} {log.model:24s} {log.seconds:5.1f}s {'OK' if log.ok else 'FAIL ' + log.error}")
print("\n단위테스트", "통과" if ok else "실패")
