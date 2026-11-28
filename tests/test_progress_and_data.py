"""약점 분석·추천, 시나리오 데이터 무결성, RAG 검색 필터, 이미지 규칙 검사, 제공자 형식 변환."""

import time

import pytest
from conftest import mon

from core import criteria, llm, progress, scenarios
from core.agents.evaluator import rule_scores
from core.agents.vision import rule_checks, safe_checks
from core.schemas import ImageExtraction


# ---------------------------------------------------------------- 진도·추천
def _done(make_session, variant, scenario, total, missed=(), appeared=()):
    s = make_session([("a", "b", mon(1, signals=list(appeared)))], scenario=scenario, variant=variant, status="reported")
    s.report = {"total": total, "rules": {"appeared_signals": {x: 1 for x in appeared}, "missed_signals": list(missed)}}
    s.started_at = time.time() + len(s.id) * 0.001
    return s


def test_recommend_without_history_starts_with_most_common():
    rec = progress.recommend(progress.analyze([]))
    assert rec.variant == "child_phone" and rec.difficulty == "normal"


def test_immunity_threshold(make_session):
    p = progress.analyze([_done(make_session, "child_phone", "family", 75),
                          _done(make_session, "address", "delivery", 74)])
    assert p.variants["child_phone"].state == "면역" and p.variants["address"].state == "접종 중"
    assert p.immune_count == 1


def test_recommend_targets_weak_signal_and_skips_immune(make_session):
    sessions = [_done(make_session, "child_phone", "family", 90, missed=["S09"], appeared=["S09"])
                for _ in range(3)]
    rec = progress.recommend(progress.analyze(sessions))
    assert rec.variant != "child_phone"                                   # 이미 면역
    assert "S09" in scenarios.VARIANT_SIGNALS[rec.variant]               # 약점 신호가 나오는 수법


def test_failed_variant_recommended_again(make_session):
    p = progress.analyze([_done(make_session, "relay", "agency", 30)])
    assert progress.recommend(p).variant == "relay"                       # 틀리면 맞을 때까지


def test_weak_signals_weighted_by_sample_size(make_session):
    p = progress.Progress(signal_seen={"S01": 1, "S03": 10}, signal_missed={"S01": 1, "S03": 9})
    assert p.weak_signals(2)[0][0] == "S03"


def test_quit_without_reply_is_not_counted(make_session):
    s = make_session([], scenario="family", variant="child_phone", status="quit")
    s.report = {"total": 60, "rules": {"appeared_signals": {}, "missed_signals": []}}
    p = progress.analyze([s])
    assert p.sessions == 0 and p.variants["child_phone"].attempts == 0


def test_sessions_are_separated_by_user(make_session, tmp_path, monkeypatch):
    from core import config
    from core.session import load_sessions
    monkeypatch.setattr(config, "SESSIONS_DIR", tmp_path)
    for i, user in enumerate(["aaaa", "bbbb", ""]):
        s = make_session([("a", "b", mon(1))])
        s.id, s.user = f"s{i}", user
        s.save()
    assert {s.id for s in load_sessions("aaaa")} == {"s0", "s2"}     # 내 기록 + ID 도입 전 기록
    assert {s.id for s in load_sessions("bbbb")} == {"s1", "s2"}     # 남의 기록은 안 보임
    assert len(load_sessions()) == 3                                 # 실험 스크립트용 전체 조회


def test_previous_scores_same_variant_only(make_session):
    a = _done(make_session, "child_phone", "family", 40)
    b = _done(make_session, "address", "delivery", 60)
    c = _done(make_session, "child_phone", "family", 80)
    a.started_at, b.started_at, c.started_at = 1, 2, 3
    assert progress.previous_scores([a, b, c], c) == [40]


# ---------------------------------------------------------------- 시나리오 데이터 무결성
def test_twelve_variants_with_complete_data():
    variants = [v for c in scenarios.CATEGORIES.values() for v in c.variants]
    assert len(variants) == 12 and len({v.key for v in variants}) == 12
    for v in variants:
        assert v.steps and v.persona and v.goals and v.rag_query and v.user_role
        assert v.category in scenarios.CATEGORIES
        sig = scenarios.VARIANT_SIGNALS[v.key]
        assert sig and set(sig) <= set(criteria.SIGNALS)
        assert "OOO" not in v.opening_hint


def test_vision_types_match_training_categories():
    """문자 분석 결과 유형 → '이 유형으로 훈련하기' 연결이 끊기지 않도록 이름이 정확히 일치해야 한다."""
    import typing

    from core.schemas import ImageVerdict
    types = set(typing.get_args(ImageVerdict.model_fields["scam_type"].annotation))
    titles = {c.title for c in scenarios.CATEGORIES.values()}
    assert types == titles | {"기타 사기", "정상 메시지"}


def test_vision_test_set_labels_use_valid_types():
    import json

    from core import config
    valid = {c.title for c in scenarios.CATEGORIES.values()} | {"기타 사기", "정상 메시지"}
    for name in ("vision_set", "vision_real"):
        p = config.EVAL_DIR / name / "labels.json"
        if p.exists():
            for item in json.loads(p.read_text(encoding="utf-8")):
                assert item["type"] in valid, item


def test_get_falls_back_to_default():
    assert scenarios.get("agency", "nope").key == "prosecutor"
    assert scenarios.get("agency", "relay").key == "relay"


# ---------------------------------------------------------------- RAG 검색 (BM25 — API 없이)
@pytest.fixture(scope="module")
def retriever():
    from core.rag import Retriever
    return Retriever(use_dense=False)


def test_rag_filters(retriever):
    from core.rag import origin_of
    hits = retriever.search("택배 반송 링크", k=5, types=("guide",), scenario="delivery", origin="fss")
    assert hits and all(d.type == "guide" and "delivery" in d.scenario and origin_of(d) == "fss" for d, _ in hits)


def test_rag_mixed_quota(retriever):
    hits = retriever.search_mixed("자녀 사칭 신분증", [(("script",), "seed", 2), (("case",), "fss", 2)], scenario="family")
    from core.rag import origin_of
    assert [origin_of(d) for d, _ in hits] == ["seed", "seed", "fss", "fss"]
    assert len({d.id for d, _ in hits}) == 4


def test_rag_official_page_quota(retriever):
    hits = retriever.search_mixed("대처법", [(("guide",), "fss-page", 1)])
    assert hits and hits[0][0].id.startswith("fss-page-")


# ---------------------------------------------------------------- 이미지 규칙 검사
def _ex(text="", sender="", urls=(), phones=(), accounts=()):
    return ImageExtraction(message_type="문자", sender=sender, extracted_text=text, urls=list(urls),
                           phone_numbers=list(phones), accounts=list(accounts), visual_cues=[])


def test_vision_rule_flags():
    flags = rule_checks(_ex("[국제발신] [OO택배] 주소 확인", "010-0000-1111",
                            urls=["http://bit.ly/x", "http://203.0.113.7/a"], phones=["010-0000-1111"]))
    joined = " ".join(flags)
    assert "단축 URL" in joined and "IP 주소" in joined and "국제발신" in joined and "개인 휴대폰" in joined


def test_vision_no_flags_for_plain_family_message():
    assert rule_checks(_ex("엄마 카드 번호가 필요해", "+82 10-0000-1111")) == []


@pytest.mark.parametrize("urls,official", [
    (["www.gov.kr"], True), (["https://www.police.go.kr/a"], True), (["http://gov-kr.invalid/fine"], False),
    (["www.gov.kr", "http://bit.ly/x"], False), ([], False),
])
def test_official_domain_check(urls, official):
    assert bool(safe_checks(_ex(urls=urls))) is official


# ---------------------------------------------------------------- 제공자 공통 형식
def test_provider_formats():
    from core import ollama_llm
    turns = llm.to_contents([("user", "시작"), ("model", "엄마 나야"), ("user", "누구세요?")])
    g = llm._g(turns)
    assert [c.role for c in g] == ["user", "model", "user"]
    m = ollama_llm._messages(turns, "sys")
    assert [x["role"] for x in m] == ["system", "user", "assistant", "user"]
    img = llm.image_part(b"\x89PNG", "image/png")
    assert ollama_llm._messages([img, "설명"], None)[0]["images"]


def test_rule_scores_ignore_unanalyzed_turns(make_session):
    s = make_session([("a", "b", mon(1)), ("c", "d", None)])
    assert len(rule_scores(s)["timeline"]) == 1
