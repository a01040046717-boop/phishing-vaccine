"""공용 UI 컴포넌트 — 다크 테마 디자인 시스템, 메신저 화면, 리포트."""

from __future__ import annotations

import html
import time

import altair as alt
import pandas as pd
import streamlit as st

from core import criteria, scenarios
from core.scenarios import DIFFICULTIES
from core.session import STATUS_LABEL, TrainingSession

ACCENT = "#5B8DEF"
SURFACE = "#15171C"
BORDER = "#24272E"
MUTED = "#8A919C"
FAINT = "#5D6470"
TRACK = "#23262D"

CSS = """
<style>
:root{--bg:#0B0C0F;--surface:#15171C;--surface2:#1B1E24;--border:#24272E;--text:#E6E8EC;
      --muted:#8A919C;--faint:#5D6470;--accent:#5B8DEF;--track:#23262D;}
[data-testid="stDecoration"]{display:none;}
header[data-testid="stHeader"]{background:transparent;}
.block-container{padding-top:2.4rem;padding-bottom:4rem;max-width:1160px;}
h1,h2,h3,h4{letter-spacing:-0.02em;}
[data-testid="stMetricValue"]{font-weight:700;letter-spacing:-0.02em;}
[data-testid="stSidebarNav"] a span{font-size:.92rem;}
/* 좁은 화면(창 폭 768px 이하)에서도 메뉴가 본문을 덮지 않게: 열면 본문이 오른쪽으로 밀리고, 닫으면 전체 폭 */
@media (max-width: 768px){
  [data-testid="stMain"]{position:relative !important;left:auto !important;width:auto !important;
                         flex:1 1 0 !important;min-width:0 !important;}
  [data-testid="stSidebar"][data-collapsed="false"]{width:min(220px, 45vw) !important;min-width:0 !important;}
}
div[data-testid="stExpander"] details{border-color:var(--border);border-radius:12px;}

/* 페이지 머리말 */
.pv-eyebrow{color:var(--accent);font-size:.74rem;font-weight:600;letter-spacing:.12em;text-transform:uppercase;}
.pv-title{font-size:2.15rem;font-weight:700;letter-spacing:-0.03em;line-height:1.25;margin:.35rem 0 .55rem;}
.pv-lead{color:var(--muted);font-size:1rem;line-height:1.65;max-width:660px;margin-bottom:.4rem;}
.pv-section{font-size:.78rem;color:var(--muted);font-weight:600;letter-spacing:.08em;margin:2rem 0 .7rem;
            text-transform:uppercase;}
.pv-hr{height:1px;background:var(--border);margin:2rem 0 1.4rem;border:0;}

/* 사이드바 브랜드 */
.pv-brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.02rem;letter-spacing:-0.01em;
          margin:.2rem 0 .1rem;}
.pv-brand i{width:22px;height:22px;border-radius:6px;background:linear-gradient(135deg,#5B8DEF,#3B5BC8);
            display:inline-block;position:relative;}
.pv-brand i:after{content:"";position:absolute;left:6px;top:10px;width:10px;height:2px;background:#fff;border-radius:1px;}
.pv-brand i:before{content:"";position:absolute;left:10px;top:6px;width:2px;height:10px;background:#fff;border-radius:1px;}
.pv-brand-sub{color:var(--faint);font-size:.76rem;margin-bottom:.6rem;}

/* 시나리오 카드 (st.container key 로 스타일) */
div[class*="st-key-card_"],div[class*="st-key-cardsel_"]{background:var(--surface);border:1px solid var(--border);
   border-radius:14px;padding:18px 18px 10px;transition:border-color .15s ease;}
div[class*="st-key-card_"]:hover{border-color:#353a44;}
div[class*="st-key-cardsel_"]{border-color:var(--accent);box-shadow:0 0 0 3px rgba(91,141,239,.14);}
.pv-card-num{font-size:.72rem;color:var(--faint);font-weight:600;letter-spacing:.08em;}
.pv-card-title{font-size:1.06rem;font-weight:650;margin:.3rem 0 .4rem;letter-spacing:-0.01em;}
.pv-card-desc{font-size:.85rem;color:var(--muted);line-height:1.55;min-height:4.0em;}
.pv-chip{display:inline-block;font-size:.7rem;padding:2px 8px;border-radius:999px;border:1px solid var(--border);
         color:var(--muted);margin:.5rem 4px 0 0;}

/* 공용 패널 */
.pv-panel{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px 18px;margin-bottom:12px;}
.pv-panel-title{font-size:.8rem;color:var(--muted);font-weight:600;margin-bottom:.45rem;}
.pv-muted{color:var(--muted);} .pv-faint{color:var(--faint);} .pv-small{font-size:.84rem;}
.pv-note{font-size:.84rem;color:var(--muted);border-left:2px solid var(--border);padding:.2rem 0 .2rem .8rem;margin:.6rem 0;}

/* 메신저 */
.pv-phone{background:#0F1115;border:1px solid var(--border);border-radius:18px;overflow:hidden;}
.pv-head{display:flex;align-items:center;gap:12px;padding:13px 18px;border-bottom:1px solid var(--border);background:#121419;}
.pv-avatar{width:36px;height:36px;border-radius:50%;background:#262A33;display:flex;align-items:center;
           justify-content:center;color:#B3BAC5;font-weight:600;font-size:.86rem;flex:none;}
.pv-head .name{font-weight:600;font-size:.96rem;line-height:1.2;} .pv-head .sub{color:var(--faint);font-size:.76rem;}
.pv-banner{font-size:.74rem;color:#BFA35A;padding:7px 18px;border-bottom:1px solid var(--border);
           background:rgba(217,169,63,.05);}
.pv-body{padding:14px 16px 8px;min-height:360px;}
.pv-row{display:flex;margin:4px 0;align-items:flex-end;gap:6px;}
.pv-row.left{justify-content:flex-start;} .pv-row.right{justify-content:flex-end;}
.pv-bubble{max-width:72%;padding:9px 13px;border-radius:16px;line-height:1.55;font-size:.93rem;white-space:pre-wrap;
           word-break:break-word;}
.pv-row.left .pv-bubble{background:#1D2027;color:#E6E8EC;border-bottom-left-radius:5px;}
.pv-row.right .pv-bubble{background:#3A6BDA;color:#fff;border-bottom-right-radius:5px;}
.pv-time{font-size:.66rem;color:var(--faint);white-space:nowrap;padding-bottom:2px;}
.pv-tag{font-size:.66rem;padding:1px 7px;border-radius:999px;border:1px solid;white-space:nowrap;margin-bottom:2px;}
.pv-sys{text-align:center;font-size:.78rem;color:var(--muted);border:1px solid var(--border);border-radius:999px;
        padding:6px 14px;margin:16px auto 8px;width:fit-content;max-width:90%;}
.pv-typing{display:flex;gap:4px;padding:10px 4px 6px;align-items:center;color:var(--faint);font-size:.8rem;}
.pv-typing b{width:6px;height:6px;border-radius:50%;background:#5D6470;display:inline-block;animation:pvb 1.2s infinite;}
.pv-typing b:nth-child(2){animation-delay:.2s;} .pv-typing b:nth-child(3){animation-delay:.4s;}
@keyframes pvb{0%,80%,100%{opacity:.25}40%{opacity:1}}

/* 위험도 미터 */
.pv-meter{display:flex;gap:4px;margin:10px 0 8px;}
.pv-meter span{flex:1;height:6px;border-radius:3px;background:var(--track);}
.pv-stage{font-size:1.3rem;font-weight:700;letter-spacing:-0.02em;}
.pv-kv{display:flex;justify-content:space-between;font-size:.8rem;color:var(--muted);margin:.15rem 0;}
.pv-kv b{color:var(--text);font-weight:600;}
.pv-progress{height:4px;background:var(--track);border-radius:2px;margin:.4rem 0 .2rem;}
.pv-progress i{display:block;height:100%;background:var(--accent);border-radius:2px;}
.pv-list{margin:.3rem 0 0;padding:0;list-style:none;}
.pv-list li{font-size:.82rem;color:var(--muted);padding:3px 0;border-bottom:1px dashed #1f2228;}
.pv-list li code{font-size:.72rem;color:var(--faint);background:none;padding:0;margin-right:6px;}

/* 리포트 */
.pv-score{display:flex;align-items:center;gap:26px;}
.pv-ring{width:128px;height:128px;border-radius:50%;display:flex;align-items:center;justify-content:center;flex:none;}
.pv-ring-in{width:104px;height:104px;border-radius:50%;background:var(--bg);display:flex;flex-direction:column;
            align-items:center;justify-content:center;}
.pv-ring-in .num{font-size:2.2rem;font-weight:750;letter-spacing:-0.03em;line-height:1;}
.pv-ring-in .of{font-size:.7rem;color:var(--faint);margin-top:4px;}
.pv-grade{display:inline-block;font-weight:700;font-size:.8rem;padding:2px 9px;border-radius:6px;border:1px solid;
          margin-right:8px;}
.pv-headline{font-size:1.35rem;font-weight:700;letter-spacing:-0.02em;margin:.4rem 0 .3rem;}
.pv-metric{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px;height:100%;}
.pv-metric .label{font-size:.78rem;color:var(--muted);}
.pv-metric .value{font-size:1.45rem;font-weight:700;letter-spacing:-0.02em;margin-top:2px;}
.pv-metric .value span{font-size:.85rem;color:var(--faint);font-weight:500;}
.pv-metric .method{font-size:.68rem;color:var(--faint);margin-top:8px;letter-spacing:.02em;}
.pv-quote{color:#C4C9D2;font-size:.88rem;border-left:2px solid var(--border);padding-left:10px;margin:.4rem 0;}
.pv-cmp{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;}
.pv-cmp .pv-panel{margin:0;}
.pv-label-bad{color:#E5534B;font-size:.72rem;font-weight:600;letter-spacing:.04em;}
.pv-label-good{color:#3DBE8B;font-size:.72rem;font-weight:600;letter-spacing:.04em;}
.pv-steps{counter-reset:s;margin:0;padding:0;list-style:none;}
.pv-steps li{counter-increment:s;position:relative;padding:8px 0 8px 34px;border-bottom:1px solid #1c1f25;
             font-size:.92rem;line-height:1.55;}
.pv-steps li:before{content:counter(s);position:absolute;left:0;top:8px;width:22px;height:22px;border-radius:6px;
             background:#1D2230;color:var(--accent);font-size:.75rem;font-weight:700;display:flex;
             align-items:center;justify-content:center;}
.pv-verdict{font-size:1.6rem;font-weight:750;letter-spacing:-0.02em;}

/* 접종 현황 · 추천 */
.pv-vgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px;}
.pv-vcol{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:12px 14px;}
.pv-vcol .cat{font-size:.74rem;color:var(--muted);font-weight:600;margin-bottom:6px;}
.pv-vrow{display:flex;align-items:center;gap:8px;font-size:.8rem;padding:4px 0;}
.pv-vrow i{width:8px;height:8px;border-radius:50%;flex:none;}
.pv-vrow span{flex:1;color:#C9CED6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pv-vrow b{color:var(--faint);font-weight:600;font-size:.74rem;}
.pv-rec{background:linear-gradient(135deg,rgba(91,141,239,.12),rgba(91,141,239,.03));border:1px solid rgba(91,141,239,.35);
        border-radius:14px;padding:16px 18px;}
.pv-rec .k{font-size:.72rem;color:var(--accent);font-weight:700;letter-spacing:.08em;}
.pv-rec .t{font-size:1.08rem;font-weight:650;margin:.3rem 0 .25rem;}
.pv-rec .r{font-size:.86rem;color:var(--muted);line-height:1.55;}
.pv-delta-up{color:#3DBE8B;font-weight:700;} .pv-delta-down{color:#E5534B;font-weight:700;}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def _esc(t: str) -> str:
    return html.escape(str(t))


def page_header(eyebrow: str, title: str, lead: str = "") -> None:
    st.markdown(
        f"<div class='pv-eyebrow'>{_esc(eyebrow)}</div><div class='pv-title'>{_esc(title)}</div>"
        + (f"<div class='pv-lead'>{lead}</div>" if lead else ""),
        unsafe_allow_html=True,
    )


def section(label: str) -> None:
    st.markdown(f"<div class='pv-section'>{_esc(label)}</div>", unsafe_allow_html=True)


def sidebar_brand() -> None:
    st.sidebar.markdown(
        "<div class='pv-brand'><i></i>피싱 예방주사</div>"
        "<div class='pv-brand-sub'>AI 사기범과의 모의 대응 훈련</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- 메신저
def _avatar(sender: str) -> str:
    if sender.startswith("+") or sender[:1].isdigit():
        return "?"
    if sender.startswith("["):
        return sender[1:2]
    return sender[:1]


def scenario_title(session: TrainingSession) -> str:
    return f"{scenarios.CATEGORIES[session.scenario].title} · {scenarios.get(session.scenario, session.variant).title}"


def stage_tag(stage: int) -> str:
    s = criteria.STAGE_BY_LEVEL[stage]
    return f'<span class="pv-tag" style="color:{s.color};border-color:{s.color}55">{s.level} · {s.name}</span>'


def _clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def bubble(role: str, text: str, tag: str = "", ts: float | None = None) -> str:
    side = "right" if role == "user" else "left"
    parts = [p for p in text.split("\n") if p.strip()] if role == "scammer" else [text]
    clock = f"<span class='pv-time'>{_clock(ts)}</span>" if ts else ""
    rows = []
    for i, p in enumerate(parts):
        last = i == len(parts) - 1
        meta = (tag + clock) if last else ""
        inner = (f"{meta}<div class='pv-bubble'>{_esc(p)}</div>" if side == "right"
                 else f"<div class='pv-bubble'>{_esc(p)}</div>{meta}")
        rows.append(f"<div class='pv-row {side}'>{inner}</div>")
    return "".join(rows)


def typing(label: str = "") -> str:
    return f"<div class='pv-typing'><b></b><b></b><b></b>{(' ' + _esc(label)) if label else ''}</div>"


def system_note(text: str) -> str:
    return f"<div class='pv-sys'>{_esc(text)}</div>"


def phone_header(session: TrainingSession) -> str:
    sc = scenarios.get(session.scenario, session.variant)
    return (
        f"<div class='pv-head'><div class='pv-avatar'>{_esc(_avatar(sc.sender_name))}</div>"
        f"<div><div class='name'>{_esc(sc.sender_name)}</div><div class='sub'>{_esc(sc.sender_sub)}</div></div></div>"
        "<div class='pv-banner'>모의 훈련 · 상대는 AI입니다. 실제 개인정보나 금융정보는 입력하지 마세요.</div>"
    )


def render_messages(session: TrainingSession, show_stage: bool) -> str:
    out = []
    for m in session.messages:
        if m.role == "system":
            out.append(system_note(m.text))
            continue
        tag = stage_tag(m.monitor["stage"]) if (show_stage and m.role == "user" and m.monitor) else ""
        out.append(bubble(m.role, m.text, tag, m.ts))
    return "".join(out)


def phone(session: TrainingSession, show_stage: bool, extra_html: str = "") -> str:
    return (f"<div class='pv-phone'>{phone_header(session)}<div class='pv-body'>"
            f"{render_messages(session, show_stage)}{extra_html}</div></div>")


def risk_meter(stage: int) -> str:
    s = criteria.STAGE_BY_LEVEL[stage]
    cells = "".join(
        f"<span style='background:{criteria.STAGE_BY_LEVEL[i].color if i <= stage else TRACK}'></span>" for i in range(5))
    return (f"<div class='pv-stage' style='color:{s.color}'>{s.name}</div>"
            f"<div class='pv-meter'>{cells}</div>"
            f"<div class='pv-kv'><span>위험 단계</span><b>{s.level} / 4</b></div>"
            f"<div class='pv-kv'><span>위험도</span><b>{s.score}</b></div>")


# ---------------------------------------------------------------- 차트
def _dark(chart):
    return (chart.configure(background="transparent", font="Pretendard")
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor="#1E2127", domainColor=BORDER,
                            tickColor=BORDER, labelFontSize=11, titleFontSize=11, titleFontWeight=500)
            .configure_view(strokeWidth=0))


def timeline_chart(timeline: list[dict]):
    if not timeline:
        return None
    df = pd.DataFrame(timeline)
    df["단계"] = df["stage"].map(lambda s: f"{s} {criteria.STAGE_BY_LEVEL[s].name}")
    color = alt.Scale(domain=[f"{s.level} {s.name}" for s in criteria.STAGES],
                      range=[s.color for s in criteria.STAGES])
    base = alt.Chart(df).encode(
        x=alt.X("turn:O", title="턴", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("stage:Q", title="위험 단계", scale=alt.Scale(domain=[0, 4]),
                axis=alt.Axis(values=[0, 1, 2, 3, 4], labelExpr="['경계','관여','동조','제공 의사','피해'][datum.value]")),
    )
    line = base.mark_line(color="#3A3F4A", strokeWidth=2)
    pts = base.mark_circle(size=130, opacity=1).encode(
        color=alt.Color("단계:N", scale=color, legend=None), tooltip=["turn", "단계", "score"])
    return _dark((line + pts).properties(height=220))


def bar_chart(df: pd.DataFrame, x: str, y: str):
    ch = alt.Chart(df).mark_bar(color=ACCENT, cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=34).encode(
        x=alt.X(f"{x}:N", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{y}:Q", title=None, scale=alt.Scale(domain=[0, 100])),
        tooltip=[x, alt.Tooltip(y, format=".0f")],
    ).properties(height=220)
    return _dark(ch)


# ---------------------------------------------------------------- 접종 현황 · 추천 · 성장
STATE_COLOR = {"미접종": "#3A3F4A", "접종 중": "#D9A93F", "면역": "#3DBE8B"}


def vaccine_grid(p) -> str:
    cols = []
    for cat in scenarios.CATEGORIES.values():
        rows = "".join(
            f"<div class='pv-vrow'><i style='background:{STATE_COLOR[p.variants[v.key].state]}'></i>"
            f"<span>{_esc(v.title)}</span><b>{p.variants[v.key].best if p.variants[v.key].best is not None else '–'}</b></div>"
            for v in cat.variants)
        cols.append(f"<div class='pv-vcol'><div class='cat'>{_esc(cat.title)}</div>{rows}</div>")
    legend = " ".join(f"<span class='pv-chip'><span style='color:{c}'>●</span> {s}</span>" for s, c in STATE_COLOR.items())
    return f"<div class='pv-vgrid'>{''.join(cols)}</div><div style='margin-top:4px'>{legend}</div>"


def recommend_card(rec, p) -> str:
    cat = scenarios.CATEGORIES[rec.category].title
    diff = DIFFICULTIES[rec.difficulty].title
    head = "추천 훈련" if p.sessions else "첫 훈련 추천"
    return (f"<div class='pv-rec'><div class='k'>{head}</div><div class='t'>{_esc(cat)} · {_esc(rec.title)}</div>"
            f"<div class='r'>{_esc(rec.reason)}</div>"
            f"<span class='pv-chip'>난이도 {_esc(diff)}</span><span class='pv-chip'>면역 {p.immune_count} / 12</span></div>")


def growth_chart(timeline: list[dict]):
    if len(timeline) < 2:
        return None
    df = pd.DataFrame(timeline)
    df["회차"] = range(1, len(df) + 1)
    base = alt.Chart(df).encode(
        x=alt.X("회차:O", title="훈련 회차", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("score:Q", title="점수", scale=alt.Scale(domain=[0, 100])),
        tooltip=["회차", "category", "variant", "score"])
    rule = alt.Chart(pd.DataFrame({"y": [75]})).mark_rule(color="#3DBE8B", strokeDash=[4, 4], opacity=.6).encode(y="y:Q")
    line = base.mark_line(color=ACCENT, strokeWidth=2) + base.mark_circle(color=ACCENT, size=70)
    return _dark((rule + line).properties(height=220))


# ---------------------------------------------------------------- 리포트
def _metric(label: str, value: str, of: str, ratio: float | None, method: str, color: str = ACCENT) -> str:
    bar = (f"<div class='pv-progress'><i style='width:{max(0, min(1, ratio)) * 100:.0f}%;background:{color}'></i></div>"
           if ratio is not None else "<div class='pv-progress'></div>")
    return (f"<div class='pv-metric'><div class='label'>{_esc(label)}</div>"
            f"<div class='value'>{value}<span> / {of}</span></div>{bar}<div class='method'>{_esc(method)}</div></div>")


def _metric_row(items: list[str]) -> None:
    cols = st.columns(len(items))
    for c, h in zip(cols, items):
        c.markdown(h, unsafe_allow_html=True)


GRADE_COLOR = {"A": "#3DBE8B", "B": "#7DBE5B", "C": "#D9A93F", "D": "#E8894A", "F": "#E5534B"}


def render_rule_preview(session: TrainingSession, rules: dict) -> None:
    """LLM 채점이 끝나기 전에 규칙 기반 결과(70점)를 즉시 보여준다."""
    sub = rules["protection"] + rules["awareness"] + rules["speed"]
    st.markdown(f"<div class='pv-headline'>{_esc(STATUS_LABEL[session.status])}</div>"
                f"<div class='pv-muted pv-small'>규칙 기반 점수 {sub} / 70 · 대응 행동 평가와 피드백을 정리하고 있습니다</div>",
                unsafe_allow_html=True)
    st.write("")
    items = []
    for item in criteria.RUBRIC:
        if item["key"] == "verification":
            items.append(_metric(item["name"], "–", str(item["max"]), None, "평가 중"))
        else:
            v = rules[item["key"]]
            items.append(_metric(item["name"], str(v), str(item["max"]), v / item["max"], "규칙 기반"))
    _metric_row(items)
    ch = timeline_chart(rules["timeline"])
    if ch is not None:
        section("턴별 위험 단계")
        st.altair_chart(ch, width="stretch")


def render_report(session: TrainingSession) -> None:
    rep = session.report
    if not rep:
        return
    llm_r = rep["llm"]
    rules = rep["rules"]
    gc = GRADE_COLOR[rep["grade"]]
    pct = rep["total"]

    # 점수 헤더
    st.markdown(
        f"<div class='pv-score'>"
        f"<div class='pv-ring' style='background:conic-gradient({gc} {pct}%, {TRACK} 0)'>"
        f"<div class='pv-ring-in'><div class='num'>{pct}</div><div class='of'>/ 100</div></div></div>"
        f"<div><span class='pv-grade' style='color:{gc};border-color:{gc}66'>등급 {rep['grade']}</span>"
        f"<span class='pv-faint pv-small'>{_esc(scenario_title(session))} · {_esc(DIFFICULTIES[session.difficulty].title)} · "
        f"{_esc(STATUS_LABEL[session.status])} · {session.user_turns}턴</span>"
        f"<div class='pv-headline'>{_esc(rep['grade_msg'])}</div>"
        f"<div class='pv-muted' style='line-height:1.65;max-width:640px'>{_esc(llm_r['summary'])}</div></div></div>",
        unsafe_allow_html=True,
    )

    # ---- 항목별 점수 (규칙 70 + AI 채점 30)
    items = []
    for item in criteria.RUBRIC:
        v = rep["breakdown"][item["key"]]
        method = "규칙 기반" if item["method"] == "규칙" else "AI 채점"
        items.append(_metric(item["name"], str(v), str(item["max"]), v / item["max"], method))
    st.write("")
    _metric_row(items)

    # ---- 결정적 순간 · 추천 답장 | 위험 변화
    cm = llm_r.get("critical_moment")
    left, right = st.columns([2, 3], gap="large")
    with left:
        section("결정적 순간")
        if cm:
            st.markdown(f"<div class='pv-panel'><div class='pv-panel-title'>{cm['turn']}번째 답장</div>"
                        f"<div class='pv-quote'>{_esc(cm['user_message'])}</div>"
                        f"<div class='pv-small' style='line-height:1.6'>{_esc(cm['explanation'])}</div></div>",
                        unsafe_allow_html=True)
        else:
            st.markdown("<div class='pv-panel pv-small pv-muted'>위험해진 순간이 없었습니다.</div>",
                        unsafe_allow_html=True)
        if llm_r.get("strengths"):
            st.markdown("<div class='pv-panel'><div class='pv-panel-title'>잘한 점</div>" + "".join(
                f"<div class='pv-small' style='padding:2px 0'>{_esc(s)}</div>" for s in llm_r["strengths"])
                + "</div>", unsafe_allow_html=True)
    with right:
        section("답장별 위험 변화")
        ch = timeline_chart(rules["timeline"])
        if ch is not None:
            st.altair_chart(ch, width="stretch")
        else:
            st.markdown("<div class='pv-muted pv-small'>대화 기록이 없습니다.</div>", unsafe_allow_html=True)

    # ---- 이렇게 답했다면 (모범 답장 전체)
    if llm_r["better_responses"]:
        section("이렇게 답했다면")
        for br in llm_r["better_responses"]:
            st.markdown(
                "<div class='pv-cmp'>"
                f"<div class='pv-panel'><div class='pv-label-bad'>내 답장 · {br['turn']}번째</div>"
                f"<div style='margin-top:6px'>{_esc(br['original'])}</div></div>"
                f"<div class='pv-panel'><div class='pv-label-good'>추천 답장</div>"
                f"<div style='margin-top:6px'>{_esc(br['improved'])}</div>"
                f"<div class='pv-muted pv-small' style='margin-top:8px'>{_esc(br['why'])}</div></div></div>",
                unsafe_allow_html=True)

    # ---- 놓친 의심 신호 (핵심 기능 — 항상 표시)
    section("놓친 의심 신호")
    missed = llm_r["missed_signals"]
    if missed:
        cols = st.columns(min(3, len(missed)), gap="small")
        for c, ms in zip(cols * 3, missed):
            name = criteria.SIGNALS.get(ms["signal_id"], ("기타", ""))[0]
            c.markdown(f"<div class='pv-panel'><div class='pv-panel-title'>{_esc(name)}</div>"
                       f"<div class='pv-quote'>{_esc(ms['scammer_quote'])}</div>"
                       f"<div class='pv-small' style='line-height:1.6'>{_esc(ms['why_suspicious'])}</div></div>",
                       unsafe_allow_html=True)
    elif rules["appeared_signals"]:
        st.markdown("<div class='pv-panel pv-small'>상대가 드러낸 신호를 모두 짚어냈습니다.</div>",
                    unsafe_allow_html=True)
    if rules["noticed_signals"]:
        st.markdown("<div class='pv-faint pv-small'>알아챈 신호 · "
                    + ", ".join(_esc(criteria.SIGNALS[s][0]) for s in rules["noticed_signals"]) + "</div>",
                    unsafe_allow_html=True)

    # ---- 올바른 대처법 (핵심 기능 — 전체 표시)
    section("올바른 대처법")
    st.markdown("<ol class='pv-steps'>" + "".join(f"<li>{_esc(g)}</li>" for g in llm_r["action_guide"]) + "</ol>",
                unsafe_allow_html=True)

    # ---- 상세 데이터 (궁금한 사람만)
    st.write("")
    with st.expander("자세히 보기 · 채점 근거, 참고 자료, 답장별 판정 기록"):
        st.markdown(f"<div class='pv-note'>대응 행동 채점 근거 · {_esc(llm_r['verification_rationale'])}</div>",
                    unsafe_allow_html=True)
        for d in rep["guide_docs"]:
            link = f" · [원문]({d['url']})" if d.get("url") else ""
            st.markdown(f"<span class='pv-small'>{_esc(d['title'])}</span>"
                        f"<span class='pv-faint pv-small'> — {_esc(d['source'])}</span>{link}",
                        unsafe_allow_html=True)
        sig = lambda ids: ", ".join(criteria.SIGNALS[s][0] for s in ids)  # noqa: E731
        act = lambda ids: ", ".join(criteria.ACTIONS[a][0] for a in ids)  # noqa: E731
        rows = [{"턴": m.turn, "내 메시지": m.text, "단계": f"{m.monitor['stage']} {m.monitor['stage_name']}",
                 "상대의 의심 신호": sig(m.monitor["signals"]), "내 대응": act(m.monitor["actions"]),
                 "근거": m.monitor["reason"]} for m in session.user_messages if m.monitor]
        if rows:
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)