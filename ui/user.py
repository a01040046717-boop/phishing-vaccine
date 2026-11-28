"""브라우저별 익명 사용자 ID — 회원가입 없이 여러 사람이 써도 훈련 기록·추천이 섞이지 않게 한다.

- 첫 접속 때 무작위 ID를 만들어 브라우저 쿠키(pv_uid, 1년)에 저장, 다시 오면 같은 ID로 자기 기록만 본다.
- 개인정보는 저장하지 않는다(무작위 문자열뿐). 다른 브라우저·기기, 쿠키 삭제 시에는 새 사용자로 취급된다.
"""

from __future__ import annotations

import re
import uuid

import streamlit as st

COOKIE = "pv_uid"
_VALID = re.compile(r"^[a-f0-9]{16}$")


def current_user() -> str:
    ss = st.session_state
    if "uid" not in ss:
        try:
            uid = st.context.cookies.get(COOKIE, "")
        except Exception:  # noqa: BLE001  (테스트 환경 등 쿠키를 못 읽는 경우)
            uid = ""
        if not isinstance(uid, str):
            uid = ""
        ss.uid_saved = bool(_VALID.match(uid or ""))
        ss.uid = uid if ss.uid_saved else uuid.uuid4().hex[:16]
    if not ss.get("uid_saved"):
        # 쿠키 저장 (같은 출처 문서에 스크립트 실행 → 새로고침·재방문 시 서버가 쿠키로 같은 ID를 읽음)
        st.html(f"<script>document.cookie='{COOKIE}={ss.uid}; path=/; max-age=31536000; SameSite=Lax';</script>",
                unsafe_allow_javascript=True)
        ss.uid_saved = True
    return ss.uid
