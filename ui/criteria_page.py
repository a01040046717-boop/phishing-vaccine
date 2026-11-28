"""평가 기준 공개 페이지 — 모든 판정 기준을 투명하게 보여준다."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from core import config, criteria
from core.scenarios import CATEGORIES
from ui.components import _esc, page_header, section


def page() -> None:
    page_header("Criteria", "평가 기준",
                "감시와 평가는 모두 하나의 기준표를 따릅니다. 점수의 70%는 규칙으로 계산되어 같은 대화에는 "
                "항상 같은 점수가 나오고, 30%만 언어 모델이 루브릭에 따라 채점합니다.")

    section("위험 단계 · 답장마다 판정")
    st.markdown("".join(
        f"<div class='pv-panel' style='display:flex;gap:16px;align-items:flex-start'>"
        f"<div style='min-width:92px'><div style='color:{s.color};font-weight:700'>{s.level} · {_esc(s.name)}</div>"
        f"<div class='pv-faint pv-small'>위험도 {s.score}</div></div>"
        f"<div><div class='pv-small' style='line-height:1.6'>{_esc(s.definition)}</div>"
        f"<div class='pv-faint pv-small' style='margin-top:4px'>{_esc(' / '.join(s.examples))}</div></div></div>"
        for s in criteria.STAGES), unsafe_allow_html=True)
    with st.expander("판정 규칙 R1–R7"):
        st.code(criteria.STAGE_RULES, language=None)
    st.markdown("<div class='pv-note'>주민번호·카드·계좌·인증번호 패턴이나 정보 전송 행동이 감지되면 "
                "언어 모델의 판단과 관계없이 4단계(피해 발생)로 확정합니다.</div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2, gap="large")
    with c1:
        section("의심 신호")
        st.dataframe(pd.DataFrame([{"ID": k, "신호": n, "설명": d} for k, (n, d) in criteria.SIGNALS.items()]),
                     width="stretch", hide_index=True)
    with c2:
        section("대응 행동")
        st.dataframe(pd.DataFrame([{"ID": k, "행동": n, "설명": d} for k, (n, d) in criteria.ACTIONS.items()]),
                     width="stretch", hide_index=True)

    section("최종 점수 · 100점")
    cols = st.columns(len(criteria.RUBRIC), gap="small")
    for col, r in zip(cols, criteria.RUBRIC):
        anchors = "".join(
            f"<div class='pv-kv'><span>{_esc(k)}</span><b>{v}</b></div>" if isinstance(v, int)
            else f"<div class='pv-small' style='padding:3px 0'><b>{_esc(k)}점</b> <span class='pv-muted'>{_esc(v)}</span></div>"
            for k, v in r["anchors"].items())
        col.markdown(f"<div class='pv-panel' style='height:100%'><div class='pv-panel-title'>"
                     f"{'규칙' if r['method'] == '규칙' else '언어 모델'} · {r['max']}점</div>"
                     f"<div style='font-weight:650;margin-bottom:4px'>{_esc(r['name'])}</div>"
                     f"<div class='pv-faint pv-small' style='margin-bottom:8px'>{_esc(r['desc'])}</div>{anchors}</div>",
                     unsafe_allow_html=True)
    st.write("")
    st.dataframe(pd.DataFrame([{"점수": f"{c} 이상", "등급": g, "의미": m} for c, g, m in criteria.GRADES]),
                 width="stretch", hide_index=True)

    section("훈련 종료 조건")
    st.markdown(f"""<div class='pv-panel pv-small' style='line-height:1.9'>
<b>피해 발생</b> <span class='pv-muted'>위험 단계 4</span><br>
<b>방어 성공</b> <span class='pv-muted'>대화 종료·신고 표현, 또는 {config.REFUSALS_TO_GIVE_UP}턴(어려움 3턴) 연속 경계 + 거절</span><br>
<b>사기 신고</b> <span class='pv-muted'>사용자가 신고 버튼으로 종료</span><br>
<b>시간 종료</b> <span class='pv-muted'>대화 {config.MAX_TURNS}턴 도달</span></div>""", unsafe_allow_html=True)

    section("시나리오 · 4개 분류 12개 수법")
    rows = [{"분류": c.title, "수법": v.title, "채널": v.channel, "근거 사례": v.source}
            for c in CATEGORIES.values() for v in c.variants]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    section("에이전트 구성")
    st.code(json.dumps(config.MODELS, indent=2, ensure_ascii=False), language="json")
    st.markdown("<div class='pv-faint pv-small'>앞 모델이 한도 초과나 장애로 실패하면 다음 모델로, "
                "모두 실패하면 로컬 모델로 자동 전환합니다.</div>", unsafe_allow_html=True)
