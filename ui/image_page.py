"""의심 문자 캡처 분석 페이지 (VLM)."""

from __future__ import annotations

import streamlit as st

from core import config, criteria, llm
from core.agents import vision
from core.scenarios import CATEGORIES
from ui.components import _esc, page_header, section

SAMPLES_DIR = config.DATA_DIR / "samples"
TYPE_TO_CATEGORY = {c.title: k for k, c in CATEGORIES.items()}
VERDICT_COLOR = {"사기 가능성 높음": "#E5534B", "주의 필요": "#E8894A", "정상으로 보임": "#3DBE8B"}


def _sample_label(name: str) -> str:
    return name.split("_", 1)[-1].rsplit(".", 1)[0].replace("_", " ")


def page() -> None:
    page_header("Message Check", "받은 문자, 사기인지 확인해 보세요",
                "문자나 메신저 화면을 캡처해 올리면 내용을 읽고, 금융감독원 사례와 비교해 사기 가능성을 알려 드립니다.")
    st.markdown("<div class='pv-note'>캡처에 이름·전화번호 같은 개인정보가 보이면 가린 뒤 올려 주세요. "
                "이미지는 저장하지 않습니다.</div>", unsafe_allow_html=True)

    up = st.file_uploader("이미지 업로드", type=["png", "jpg", "jpeg", "webp"], label_visibility="collapsed")
    samples = sorted(SAMPLES_DIR.glob("*.png")) if SAMPLES_DIR.exists() else []
    data, mime = None, "image/png"
    if up:
        data, mime = up.getvalue(), up.type or "image/png"
    elif samples:
        pick = st.segmented_control("예시 이미지로 체험", [p.name for p in samples], format_func=_sample_label,
                                    key="sample_pick")
        if pick:
            data = (SAMPLES_DIR / pick).read_bytes()
    if not data:
        return

    c1, c2 = st.columns([2, 3], gap="large")
    c1.image(data, width="stretch")
    key = f"img_{hash(data)}"
    with c2:
        if key not in st.session_state:
            if st.button("분석하기", type="primary", width="stretch", icon=":material/search:"):
                try:
                    with st.spinner("이미지를 읽고 있습니다"):
                        ex, flags = vision.extract(data, mime)
                    # 판정을 기다리는 동안 읽어낸 내용과 규칙 검사 결과를 먼저 보여준다
                    section("읽어낸 내용")
                    st.code(ex.extracted_text or "(글자 없음)", language=None)
                    if flags:
                        section("바로 확인된 사실")
                        for f in flags:
                            st.markdown(f"<div class='pv-small' style='padding:2px 0'>{_esc(f)}</div>",
                                        unsafe_allow_html=True)
                    with st.spinner("유사 사례와 비교하고 있습니다"):
                        st.session_state[key] = vision.judge(ex, flags)
                except llm.LLMUnavailable as e:
                    st.error(f"분석하지 못했습니다. ({str(e)[:120]})")
                    return
                st.rerun()
            return
        res = st.session_state[key]
        v = res["verdict"]
        color = VERDICT_COLOR[v["verdict"]]
        p = v["scam_probability"]
        st.markdown(
            f"<div class='pv-eyebrow' style='color:{color}'>{_esc(v['scam_type'])}</div>"
            f"<div class='pv-verdict' style='color:{color}'>{_esc(v['verdict'])}</div>"
            f"<div class='pv-kv' style='margin-top:10px'><span>사기 가능성</span><b>{p}%</b></div>"
            f"<div class='pv-progress'><i style='width:{p}%;background:{color}'></i></div>"
            f"<div class='pv-muted' style='margin-top:12px;line-height:1.65'>{_esc(v['reasoning'])}</div>",
            unsafe_allow_html=True,
        )
        section("지금 할 일")
        st.markdown("<ol class='pv-steps'>" + "".join(f"<li>{_esc(a)}</li>" for a in v["recommended_actions"])
                    + "</ol>", unsafe_allow_html=True)
        # 분석한 유형 → 같은 분류의 모의 훈련으로 바로 연결 (받은 문자로 배우기)
        cat_key = TYPE_TO_CATEGORY.get(v["scam_type"])
        if cat_key:
            if st.button(f"이 유형으로 훈련하기 · {v['scam_type']}", type="primary", width="stretch",
                         icon=":material/school:"):
                ss = st.session_state
                ss.pick_cat, ss.pick_var, ss.manual_open = cat_key, CATEGORIES[cat_key].default.key, True
                ss.pop("sess", None)
                if "_train_page" in ss:
                    st.switch_page(ss["_train_page"])
                st.rerun()
        elif v["scam_type"] == "기타 사기":
            st.markdown("<div class='pv-note'>이 유형은 아직 모의 훈련이 없어요. 위의 할 일을 따르고, "
                        "피해가 의심되면 112 또는 금융감독원 1332에 바로 신고하세요.</div>", unsafe_allow_html=True)

    section("의심 근거")
    for f in v["red_flags"]:
        name = criteria.SIGNALS.get(f["signal_id"], ("기타", ""))[0]
        st.markdown(f"<div class='pv-panel'><div class='pv-panel-title'>{_esc(name)}</div>"
                    f"<div class='pv-quote'>{_esc(f['evidence'])}</div>"
                    f"<div class='pv-small' style='line-height:1.6'>{_esc(f['explanation'])}</div></div>",
                    unsafe_allow_html=True)
    if v["safe_points"]:
        section("정상으로 볼 수 있는 점")
        for s in v["safe_points"]:
            st.markdown(f"<div class='pv-small' style='padding:3px 0'>{_esc(s)}</div>", unsafe_allow_html=True)
    with st.expander("자세히 보기 · 규칙 검사와 읽어낸 내용"):
        for f in res["rule_flags"]:
            st.markdown(f"<div class='pv-small' style='padding:3px 0'>{_esc(f)}</div>", unsafe_allow_html=True)
        st.json(res["extraction"])
    with st.expander("참고한 사례와 자료"):
        for d in res["cases"] + res["guides"]:
            link = f" · [원문]({d['url']})" if d.get("url") else ""
            st.markdown(f"<span class='pv-small'>{_esc(d['title'])}</span>"
                        f"<span class='pv-faint pv-small'> — {_esc(d['source'])}</span>{link}",
                        unsafe_allow_html=True)
