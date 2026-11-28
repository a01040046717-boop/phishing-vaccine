"""RAG 검색 품질 점검: 각 에이전트가 실제로 쓰는 질의·출처 혼합 방식 그대로 상위 결과 확인."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import rag  # noqa: E402
from core.scenarios import SCENARIOS  # noqa: E402

t0 = time.time()
r = rag.get_retriever()
n_fss = sum(1 for d in r.docs if rag.origin_of(d) == "fss")
print(f"문서 {len(r.docs)}개 (금감원 {n_fss} / 자체 {len(r.docs) - n_fss}) / 모드 {r.mode} / {time.time() - t0:.1f}s {r.dense_error}")


def show(hits):
    for d, s in hits:
        print(f"   {s:.2f} [{rag.origin_of(d):4s}] {d.id:24s} {d.title[:55]}")


print("\n=== 사기범: 대화체 예시 2 + 금감원 사례 2 ===")
for key, sc in SCENARIOS.items():
    print(f"[{sc.title}]")
    show(r.search_mixed(sc.rag_query, [(("script",), "seed", 2), (("case",), "fss", 2)], scenario=key))

print("\n=== 평가자: 금감원 가이드 2 + 요약 가이드 2 ===")
for key, q in [("family", "가족 사칭 대처법 낯선 번호 신분증"), ("agency", "수사기관 사칭 대처법 안전계좌"),
               ("delivery", "택배 스미싱 대처법 링크 앱 설치"), ("loan", "저금리 대출 빙자 대처법 선입금")]:
    print(f"[{key}]")
    show(r.search_mixed(q, [(("guide",), "fss-page", 1), (("guide",), "fss", 1), (("guide",), "seed", 2)],
                        scenario=key))

print("\n=== VLM: 금감원 사례 3 ===")
for q in ["[Web발신] 과태료 미납 고지서 확인 http://", "엄마 나 폰 고장나서 문자로 연락해 상품권 사줘"]:
    print(f"q='{q}'")
    show(r.search_mixed(q, [(("case",), "fss", 3)]))
