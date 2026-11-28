"""모의 훈련 페이지."""

from __future__ import annotations

import time

import streamlit as st

from core import config, criteria, engine, llm, progress, scenarios
from core.agents import evaluator
from core.scenarios import CATEGORIES, DIFFICULTIES
from core.session import Message, load_sessions
from ui.user import current_user
from ui.components import (
    _esc, bubble, page_header, phone, recommend_card, render_report, render_rule_preview, risk_meter,
    scenario_title, section, typing, vaccine_grid,
)

ACTIONS = [
    (":material/badge:", "신분증 사진 보내기", "[신분증 사진 전송]"),
    (":material/credit_card:", "카드 사진 보내기", "[카드 앞뒷면 사진 전송]"),
    (":material/link:", "링크 열기", "[링크 접속함]"),
    (":material/install_mobile:", "앱 설치하기", "[앱 설치 완료]"),
    (":material/payments:", "송금하기", "[송금 완료]"),
    (":material/redeem:", "상품권 핀번호 보내기", "[상품권 핀번호 전송]"),
]

END_NOTES = {
    "compromised": "실제 상황이었다면 이 시점에 피해가 발생했습니다",
    "defended": "상대가 대화를 포기했습니다 · 방어 성공",
    "reported": "사기로 판단하고 신고했습니다",
    "timeout": "대화 횟수 제한에 도달했습니다",
    "quit": "훈련을 중단했습니다",
}


# ---------------------------------------------------------------- 설정 화면
def _card(key: str, selected: bool, num: str, title: str, desc: str, chips: list[str]) -> bool:
    with st.container(key=f"{'cardsel' if selected else 'card'}_{key}"):
        st.markdown(
            f"<div class='pv-card-num'>{num}</div><div class='pv-card-title'>{_esc(title)}</div>"
            f"<div class='pv-card-desc'>{_esc(desc)}</div>"
            + "".join(f"<span class='pv-chip'>{_esc(c)}</span>" for c in chips),
            unsafe_allow_html=True,
        )
        return st.button("선택됨" if selected else "선택", key=f"btn_{key}", width="stretch",
                         type="primary" if selected else "secondary",
                         icon=":material/check:" if selected else None)


def setup_screen() -> None:
    page_header("Phishing Vaccine", "속아 보면서 배우는 피싱 대응 훈련",
                "AI가 실제 수법 그대로 말을 걸어옵니다. 평소처럼 답장해 보세요. 끝나면 놓친 점을 알려 드립니다.")

    ss = st.session_state
    ss.setdefault("pick_cat", "family")
    ss.setdefault("pick_var", CATEGORIES["family"].default.key)

    # 한 번의 클릭으로 시작: 약점 맞춤 추천 (훈련 기록 기반, LLM 호출 없음)
    p = progress.analyze(load_sessions(current_user()))
    rec = progress.recommend(p)
    c1, c2 = st.columns([3, 2], gap="large", vertical_alignment="center")
    with c1:
        st.markdown(recommend_card(rec, p), unsafe_allow_html=True)
    with c2:
        if st.button("이 훈련 시작하기", type="primary", width="stretch", icon=":material/play_arrow:", key="rec_start"):
            _start(rec.category, rec.difficulty, "learn", rec.variant)
        st.markdown("<div class='pv-faint pv-small' style='text-align:center;margin-top:8px'>3~5분 · 상대는 AI · "
                    "실제 개인정보는 입력하지 마세요</div>", unsafe_allow_html=True)

    st.write("")
    with st.expander("직접 고르기 · 수법과 난이도", expanded=ss.get("manual_open", False)):
        _manual_picker()

    # 처음 온 사람을 위한 진행 방식 + 다른 기능 바로가기 (가볍게)
    section("이렇게 진행돼요")
    steps = [("1", "대화하기", "AI가 실제 사기 수법으로 말을 걸어옵니다. 평소처럼 답장하세요."),
             ("2", "실시간 분석", "답장마다 위험 단계와 상대 메시지의 의심 신호를 알려 줍니다."),
             ("3", "결과 리포트", "놓친 신호, 더 나은 답장, 올바른 대처법을 정리해 드립니다.")]
    cols = st.columns(3, gap="small")
    for c, (n, t, d) in zip(cols, steps):
        c.markdown(f"<div class='pv-panel' style='height:100%'><div class='pv-card-num'>STEP {n}</div>"
                   f"<div class='pv-card-title' style='font-size:.98rem'>{t}</div>"
                   f"<div class='pv-card-desc' style='min-height:0'>{d}</div></div>", unsafe_allow_html=True)
    pages = ss.get("_pages", {})
    if pages:
        st.write("")
        c1, c2 = st.columns(2, gap="small")
        with c1:
            st.page_link(pages["image"], label="받은 문자가 의심되나요? 캡처로 확인하기", icon=":material/document_scanner:")
        with c2:
            st.page_link(pages["history"], label=f"내 훈련 기록 · 면역 {p.immune_count} / 12",
                         icon=":material/insights:")


def _manual_picker() -> None:
    ss = st.session_state
    section("01 · 수법 분류")
    cols = st.columns(4, gap="small")
    for i, (k, cat) in enumerate(CATEGORIES.items()):
        with cols[i]:
            if _card(k, ss.pick_cat == k, f"0{i + 1}", cat.title, cat.summary,
                     [f"수법 {len(cat.variants)}가지"]):
                ss.pick_cat, ss.pick_var, ss.manual_open = k, cat.default.key, True
                st.rerun()

    cat = CATEGORIES[ss.pick_cat]
    section("02 · 세부 수법")
    random_pick = st.toggle("무작위로 받기", key="pick_random",
                            help="실전처럼 어떤 수법이 올지 모르는 상태로 훈련합니다.")
    if not random_pick:
        cols = st.columns(len(cat.variants), gap="small")
        for i, v in enumerate(cat.variants):
            with cols[i]:
                if _card(f"v_{v.key}", ss.pick_var == v.key, v.channel, v.title, v.summary, []):
                    ss.pick_var, ss.manual_open = v.key, True
                    st.rerun()
        chosen = scenarios.get(cat.key, ss.pick_var)
        if chosen.source:
            st.markdown(f"<div class='pv-note'>근거 사례 · {_esc(chosen.source)}</div>", unsafe_allow_html=True)
    else:
        st.markdown(f"<div class='pv-note'>{_esc(cat.title)}의 {len(cat.variants)}가지 수법 중 하나가 무작위로 "
                    "주어집니다. 어떤 수법인지는 훈련이 끝난 뒤 공개됩니다.</div>", unsafe_allow_html=True)

    section("03 · 난이도와 모드")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        diff = st.segmented_control("난이도", list(DIFFICULTIES), default="normal", key="pick_diff",
                                    format_func=lambda k: DIFFICULTIES[k].title) or "normal"
        st.markdown(f"<div class='pv-faint pv-small'>{_esc(DIFFICULTIES[diff].desc)}</div>", unsafe_allow_html=True)
    with c2:
        mode = st.segmented_control("모드", ["learn", "real"], default="learn", key="pick_mode",
                                    format_func=lambda k: {"learn": "학습", "real": "실전"}[k]) or "learn"
        st.markdown("<div class='pv-faint pv-small'>"
                    + ("대화 중 위험 단계를 실시간으로 보여 줍니다." if mode == "learn"
                       else "위험 단계를 숨기고, 훈련이 끝난 뒤에 공개합니다.")
                    + "</div>", unsafe_allow_html=True)

    st.write("")
    _, b = st.columns([3, 1])
    if b.button("훈련 시작", type="primary", width="stretch", icon=":material/play_arrow:"):
        variant = scenarios.pick_random(cat.key) if random_pick else ss.pick_var
        _start(cat.key, diff, mode, variant, hide=bool(random_pick))


def _start(category: str, difficulty: str, mode: str, variant: str, hide: bool = False) -> None:
    ss = st.session_state
    with st.spinner("시나리오를 준비하고 있습니다"):
        ss.sess = engine.new_session(category, difficulty, mode, variant)
        ss.sess.user = current_user()
    ss.hide_variant = hide
    ss.need_opening = True
    st.rerun()


# ---------------------------------------------------------------- 사이드바
def sidebar(sess) -> None:
    hidden = st.session_state.get("hide_variant") and sess.status == "active"
    title = CATEGORIES[sess.scenario].title + (" · 무작위 수법" if hidden else
                                               " · " + scenarios.get(sess.scenario, sess.variant).title)
    with st.sidebar:
        st.markdown(
            f"<div class='pv-panel'><div class='pv-panel-title'>진행 중인 훈련</div>"
            f"<div style='font-weight:600;line-height:1.4'>{_esc(title)}</div>"
            f"<span class='pv-chip'>{_esc(DIFFICULTIES[sess.difficulty].title)}</span>"
            f"<span class='pv-chip'>{'학습' if sess.mode == 'learn' else '실전'} 모드</span>"
            f"<div class='pv-kv' style='margin-top:12px'><span>대화</span><b>{sess.user_turns} / {config.MAX_TURNS}</b></div>"
            f"<div class='pv-progress'><i style='width:{min(sess.user_turns / config.MAX_TURNS, 1) * 100:.0f}%'></i></div>"
            "</div>",
            unsafe_allow_html=True,
        )

        last = next((m for m in reversed(sess.user_messages) if m.monitor), None)
        panel = "<div class='pv-panel'><div class='pv-panel-title'>위험 분석</div>"
        if sess.mode == "real" and sess.status == "active":
            panel += "<div class='pv-muted pv-small'>실전 모드에서는 훈련이 끝난 뒤 공개됩니다.</div>"
        elif last:
            mon = last.monitor
            panel += risk_meter(mon["stage"])
            if mon["signals"]:
                panel += ("<div class='pv-panel-title' style='margin-top:14px'>상대 메시지의 의심 신호</div><ul class='pv-list'>"
                          + "".join(f"<li>{_esc(criteria.SIGNALS[s][0])}</li>" for s in mon["signals"])
                          + "</ul>")
            if mon["actions"]:
                panel += ("<div class='pv-panel-title' style='margin-top:14px'>내 대응</div>"
                          + "".join(f"<span class='pv-chip'>{_esc(criteria.ACTIONS[a][0])}</span>" for a in mon["actions"]))
        else:
            panel += "<div class='pv-muted pv-small'>첫 답장을 보내면 분석이 시작됩니다.</div>"
        st.markdown(panel + "</div>", unsafe_allow_html=True)
        if last and not (sess.mode == "real" and sess.status == "active"):
            if last.monitor.get("error"):
                st.warning("이번 턴은 감시 모델 응답이 없어 규칙 판정만 적용됐습니다.")
            with st.expander("판정 근거"):
                st.markdown(f"<div class='pv-small'>{_esc(last.monitor['reason'])}</div>", unsafe_allow_html=True)
                if last.monitor["rule_hits"]:
                    st.markdown(f"<div class='pv-small' style='color:#E5534B'>규칙 탐지 · "
                                f"{_esc(', '.join(last.monitor['rule_hits']))}</div>", unsafe_allow_html=True)

        lat_s = next((x for x in reversed(sess.latency) if x["agent"] == "scammer"), None)
        lat_m = next((x for x in reversed(sess.latency) if x["agent"] == "monitor"), None)
        if lat_s or lat_m:
            used = {x.get("model", "") for x in (lat_s, lat_m) if x}
            local = config.PROVIDER == "gemini" and any(m and not m.startswith("gemini") for m in used)
            st.markdown(f"<div class='pv-faint pv-small' style='margin:4px 2px 12px'>응답 "
                        f"{lat_s['seconds'] if lat_s else '-'}s · 분석 {lat_m['seconds'] if lat_m else '-'}s"
                        + (" · 로컬 모델로 전환됨" if local else "") + "</div>", unsafe_allow_html=True)

        if sess.status == "active":
            if st.button("사기로 판단하고 신고", type="primary", width="stretch", icon=":material/flag:"):
                sess.messages.append(Message("system", END_NOTES["reported"], turn=sess.user_turns))
                engine.end(sess, "reported")
                st.rerun()
            if st.button("그만두기", width="stretch", icon=":material/close:"):
                sess.messages.append(Message("system", END_NOTES["quit"], turn=sess.user_turns))
                engine.end(sess, "quit")
                st.rerun()
        if st.button("새 훈련", width="stretch", icon=":material/refresh:"):
            st.session_state.pop("sess", None)
            st.rerun()


# ---------------------------------------------------------------- 한 턴 처리
def stream_scammer(sess, slot) -> tuple[str, float]:
    t0 = time.time()
    text = ""
    show = sess.mode == "learn"
    slot.markdown(phone(sess, show, typing()), unsafe_allow_html=True)
    for chunk in engine.scammer_stream(sess):
        text += chunk
        slot.markdown(phone(sess, show, bubble("scammer", text + " ▍")), unsafe_allow_html=True)
    return text, time.time() - t0


def run_turn(sess, user_text: str, slot) -> None:
    msg, detections = engine.add_user(sess, user_text)
    fut = engine.start_monitor(sess, msg, detections)          # 감시 에이전트: 백그라운드
    reply, secs = stream_scammer(sess, slot)                    # 사기범: 스트리밍 (동시에 실행)
    if not fut.done():
        slot.markdown(phone(sess, sess.mode == "learn", bubble("scammer", reply) + typing("분석 중")),
                      unsafe_allow_html=True)
    engine.attach_monitor(sess, msg, fut.result())
    status = engine.check_end(sess)
    if status in (None, "compromised", "timeout"):
        engine.add_scammer(sess, reply, secs)
    if status:
        engine.end(sess, status)
        sess.messages.append(Message("system", END_NOTES[status], turn=sess.user_turns))


# ---------------------------------------------------------------- 훈련 화면
def chat_screen(sess) -> None:
    sidebar(sess)
    active = sess.status == "active"
    if active:
        left, right = st.columns([5, 3], gap="large")
    else:
        left, right = st.container(), None
    with left:
        slot = st.empty()
        slot.markdown(phone(sess, sess.mode == "learn" or not active), unsafe_allow_html=True)

    try:
        if st.session_state.pop("need_opening", False):
            reply, secs = stream_scammer(sess, slot)
            engine.add_scammer(sess, reply, secs)
            st.rerun()
    except llm.LLMUnavailable as e:
        st.error(f"응답을 받지 못했습니다. 잠시 후 다시 시도해 주세요. ({str(e)[:120]})")
        st.session_state.need_opening = True
        return

    if active:
        with right:
            st.markdown("<div class='pv-panel pv-small' style='line-height:1.75'>"
                        "<div class='pv-panel-title'>이렇게 해 보세요</div>"
                        "평소처럼 아래 입력창에 답장하세요.<br>"
                        "이상하면 확인하거나 거절하고, 사기라고 확신하면 왼쪽 <b>신고</b> 버튼으로 끝내세요."
                        "</div>", unsafe_allow_html=True)
            clicked = None
            # 실제 정보를 쓰지 않고 '보냈다'고 가정하는 버튼 — 필요할 때만 펼쳐 보이게
            with st.popover("정보 보내기 연습", icon=":material/attach_file:", width="stretch"):
                st.markdown("<div class='pv-faint pv-small'>실제 정보 대신 눌러서 '보냈다'고 가정합니다.</div>",
                            unsafe_allow_html=True)
                for icon, label, marker in ACTIONS:
                    if st.button(label, width="stretch", key=f"act_{marker}", icon=icon):
                        clicked = marker
        typed = st.chat_input("메시지 보내기")
        user_text = typed or clicked
        if user_text:
            try:
                run_turn(sess, user_text, slot)
            except llm.LLMUnavailable as e:
                # 실패한 턴은 되돌려서 같은 메시지를 다시 보낼 수 있게 한다 (답장 없는 메시지가 남지 않도록)
                if sess.messages and sess.messages[-1].role == "user":
                    sess.messages.pop()
                slot.markdown(phone(sess, sess.mode == "learn"), unsafe_allow_html=True)
                st.error(f"응답을 받지 못했습니다. 같은 메시지를 다시 보내 주세요. ({str(e)[:120]})")
                return
            st.rerun()
        return

    # ---- 종료 후 리포트
    st.markdown("<hr class='pv-hr'>", unsafe_allow_html=True)
    if st.session_state.get("hide_variant"):
        st.markdown(f"<div class='pv-note'>이번 수법은 <b>{_esc(scenario_title(sess))}</b>이었습니다.</div>",
                    unsafe_allow_html=True)
    if sess.status == "quit" and sess.user_turns == 0:
        # 답장 없이 그만둔 훈련은 채점·기록하지 않는다 (연습하지 않았는데 점수가 나오면 진도·추천이 왜곡됨)
        st.markdown("<div class='pv-panel pv-muted'>답장 없이 그만둔 훈련은 점수를 매기거나 기록하지 않아요.</div>",
                    unsafe_allow_html=True)
        c1, c2, _ = st.columns([1, 1, 2])
        if c1.button("다시 시작", type="primary", width="stretch", icon=":material/replay:"):
            _start(sess.scenario, sess.difficulty, sess.mode, sess.variant)
        if c2.button("다른 수법 고르기", width="stretch", icon=":material/apps:"):
            st.session_state.pop("sess", None)
            st.rerun()
        return
    if sess.report is None:
        # 규칙 기반 70점은 즉시 계산해 먼저 보여주고, LLM 채점·피드백은 그동안 생성
        render_rule_preview(sess, evaluator.rule_scores(sess))
        with st.spinner("대응 내용을 평가하고 있습니다"):
            try:
                engine.report(sess)
            except llm.LLMUnavailable as e:
                st.error(f"리포트를 만들지 못했습니다. ({str(e)[:120]})")
                if st.button("다시 시도", icon=":material/refresh:"):
                    st.rerun()
                return
        st.rerun()
    # 재접종 효과: 같은 수법의 이전 점수와 비교
    sessions = load_sessions(current_user())
    prev = progress.previous_scores(sessions, sess)
    total = sess.report["total"]
    if prev:
        d = total - prev[-1]
        cls = "pv-delta-up" if d >= 0 else "pv-delta-down"
        msg = f"같은 수법 {len(prev) + 1}번째 훈련 · 지난번 {prev[-1]}점 → 이번 {total}점 <span class='{cls}'>{d:+d}</span>"
        if total >= progress.IMMUNE_SCORE and max(prev) < progress.IMMUNE_SCORE:
            msg += " · 이 수법에 대한 면역이 생겼습니다"
        st.markdown(f"<div class='pv-note'>{msg}</div>", unsafe_allow_html=True)
    elif total >= progress.IMMUNE_SCORE:
        st.markdown("<div class='pv-note'>첫 훈련에서 면역을 얻었습니다. 다음엔 한 단계 어려운 난이도로 도전해 보세요.</div>",
                    unsafe_allow_html=True)
    render_report(sess)

    st.markdown("<hr class='pv-hr'>", unsafe_allow_html=True)
    p = progress.analyze(sessions)
    rec = progress.recommend(p)
    left, right = st.columns([3, 2], gap="large")
    with left:
        section("다음 훈련")
        st.markdown(recommend_card(rec, p), unsafe_allow_html=True)
    with right:
        section("이어서 하기")
        retry_label = "같은 수법 다시 하기" if total >= progress.IMMUNE_SCORE else "재접종 · 같은 수법 다시"
        if st.button("추천 훈련 시작", width="stretch", type="primary", icon=":material/bolt:", key="rec_next"):
            _start(rec.category, rec.difficulty, sess.mode, rec.variant)
        if st.button(retry_label, width="stretch", icon=":material/replay:"):
            _start(sess.scenario, sess.difficulty, sess.mode, sess.variant)
        if st.button("다른 수법 고르기", width="stretch", icon=":material/apps:"):
            st.session_state.pop("sess", None)
            st.rerun()


def page() -> None:
    sess = st.session_state.get("sess")
    if sess is None:
        setup_screen()
    else:
        chat_screen(sess)
