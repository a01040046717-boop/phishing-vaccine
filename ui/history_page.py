"""훈련 기록 페이지."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from core import criteria, progress
from core.scenarios import CATEGORIES, DIFFICULTIES
from core.session import STATUS_LABEL, load_sessions
from ui.user import current_user
from ui.components import (
    _esc, _metric, _metric_row, bar_chart, growth_chart, page_header, phone, render_report, scenario_title,
    section, vaccine_grid,
)


def page() -> None:
    page_header("History", "나의 훈련 기록", "지금까지의 훈련 결과와 수법별 점수를 확인할 수 있습니다.")
    sessions = [s for s in load_sessions(current_user()) if s.report and not (s.status == "quit" and s.user_turns == 0)]
    if not sessions:
        st.markdown("<div class='pv-panel pv-muted'>아직 완료한 훈련이 없습니다. 모의 훈련에서 첫 훈련을 시작해 보세요.</div>",
                    unsafe_allow_html=True)
        return

    scores = [s.report["total"] for s in sessions]
    safe = sum(1 for s in sessions if s.status in ("defended", "reported"))
    p = progress.analyze(sessions)
    gain = p.retrain_gain()
    _metric_row([
        _metric("완료한 훈련", str(len(sessions)), "회", None, "누적"),
        _metric("평균 점수", f"{sum(scores) / len(scores):.0f}", "100", sum(scores) / len(scores) / 100, "전체 평균"),
        _metric("방어 성공률", f"{100 * safe / len(sessions):.0f}%", "100%", safe / len(sessions), "신고·방어 성공"),
        _metric("면역 획득", str(p.immune_count), "12", p.immune_count / 12, f"{progress.IMMUNE_SCORE}점 이상 수법"),
    ])

    left, right = st.columns([3, 2], gap="large")
    with left:
        section("점수 변화")
        ch = growth_chart(p.timeline)
        if ch is not None:
            st.altair_chart(ch, width="stretch")
        else:
            st.markdown("<div class='pv-muted pv-small'>훈련을 두 번 이상 하면 점수 변화가 표시됩니다.</div>",
                        unsafe_allow_html=True)
        if gain is not None:
            cls = "pv-delta-up" if gain >= 0 else "pv-delta-down"
            st.markdown(f"<div class='pv-note'>같은 수법을 다시 훈련했을 때 평균 <span class='{cls}'>{gain:+.1f}점</span> "
                        "(첫 점수 대비 최근 점수)</div>", unsafe_allow_html=True)
    with right:
        section("자주 놓친 신호")
        weak = p.weak_signals(5)
        if weak:
            st.markdown("<div class='pv-panel'>" + "".join(
                f"<div class='pv-kv'><span>{_esc(criteria.SIGNALS[s][0])}</span><b>{m} / {n}회 놓침</b></div>"
                f"<div class='pv-progress'><i style='width:{m / n * 100:.0f}%;background:#E8894A'></i></div>"
                for s, m, n in weak) + "</div>", unsafe_allow_html=True)
        else:
            st.markdown("<div class='pv-panel pv-small pv-muted'>놓친 신호가 없습니다.</div>", unsafe_allow_html=True)

    section(f"접종 현황 · 면역 {p.immune_count} / 12")
    st.markdown(vaccine_grid(p), unsafe_allow_html=True)

    rows = [{
        "일시": time.strftime("%m-%d %H:%M", time.localtime(s.started_at)),
        "분류": CATEGORIES[s.scenario].title,
        "수법": scenario_title(s).split(" · ", 1)[-1],
        "난이도": DIFFICULTIES[s.difficulty].title,
        "결과": STATUS_LABEL[s.status],
        "턴": s.user_turns,
        "점수": s.report["total"],
        "등급": s.report["grade"],
        "id": s.id,
    } for s in sessions]
    df = pd.DataFrame(rows)

    section("분류별 평균 점수")
    st.altair_chart(bar_chart(df.groupby("분류", as_index=False)["점수"].mean(), "분류", "점수"), width="stretch")
    section("전체 기록")
    st.dataframe(df.drop(columns=["id"]), width="stretch", hide_index=True)

    section("자세히 보기")
    pick = st.selectbox("훈련 선택", df["id"], label_visibility="collapsed", format_func=lambda i: next(
        f"{r['일시']} · {r['분류']} · {r['수법']} · {r['점수']}점" for r in rows if r["id"] == i))
    sess = next(s for s in sessions if s.id == pick)
    with st.expander("대화 다시 보기"):
        st.markdown(phone(sess, True), unsafe_allow_html=True)
    render_report(sess)
