"""피싱 예방주사 — Streamlit 진입점.

실행:  run_gemini.ps1 (Gemini API) / run_local.ps1 (로컬 모델, API 없음)
"""

import os
import time

import streamlit as st

# 배포 서버는 UTC라 메시지 시각이 9시간 늦게 보임 → 한국 시간으로 고정 (Windows에는 tzset이 없어 로컬 시간 그대로)
if hasattr(time, "tzset"):
    os.environ["TZ"] = "Asia/Seoul"
    time.tzset()

st.set_page_config(page_title="피싱 예방주사", page_icon=":material/vaccines:", layout="wide",
                   initial_sidebar_state="expanded")

from pathlib import Path  # noqa: E402

from core import config  # noqa: E402
from ui import criteria_page, history_page, image_page, train  # noqa: E402
from ui.components import inject_css  # noqa: E402
from ui.user import current_user  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
inject_css()
current_user()   # 브라우저별 익명 ID (훈련 기록 분리)
st.logo(str(STATIC / "logo.svg"), size="large", icon_image=str(STATIC / "logo_mark.svg"))

if config.PROVIDER == "ollama":
    from core import ollama_llm

    stat = ollama_llm.status()
    if not stat["running"]:
        st.error("로컬 모드인데 Ollama가 실행 중이 아닙니다. Ollama 앱을 켜거나 터미널에서 `ollama serve`를 실행하세요.")
        st.stop()
    if stat["missing"]:
        st.error("필요한 로컬 모델이 없습니다. 터미널에서 내려받으세요.\n\n"
                 + "\n".join(f"`ollama pull {m}`" for m in stat["missing"]))
        st.stop()

    @st.cache_resource(show_spinner=False)
    def _warm() -> float:
        from core import rag

        rag.get_retriever()            # 지식베이스 임베딩 로드
        return ollama_llm.warmup()     # 모델을 메모리에 미리 올림

    with st.spinner("로컬 모델을 준비하고 있습니다"):
        _warm()
    mode_label = f"로컬 모드 · {config.OLLAMA_MODEL}"
elif not config.API_KEY and not config.refresh_api_key():
    st.error("GEMINI_API_KEY가 없습니다. 로컬은 .env 파일(.env.example 참고), "
             "Streamlit Cloud는 앱 설정의 Secrets에 넣어 주세요.")
    st.stop()
else:
    mode_label = "Gemini API"

train_page = st.Page(train.page, title="모의 훈련", icon=":material/forum:", url_path="train", default=True)
pages = {
    "train": train_page,
    "image": st.Page(image_page.page, title="문자 분석", icon=":material/document_scanner:", url_path="image"),
    "history": st.Page(history_page.page, title="훈련 기록", icon=":material/insights:", url_path="history"),
    "criteria": st.Page(criteria_page.page, title="평가 기준", icon=":material/rule:", url_path="criteria"),
}
st.session_state["_train_page"] = train_page   # 문자 분석 → '이 유형으로 훈련하기' 이동용
st.session_state["_pages"] = pages             # 첫 화면 바로가기용
nav = st.navigation(list(pages.values()))
st.sidebar.markdown(f"<div class='pv-faint pv-small' style='margin-top:auto'>{mode_label}</div>",
                    unsafe_allow_html=True)
nav.run()
