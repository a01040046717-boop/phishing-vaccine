"""Streamlit AppTest로 UI 전체 흐름 검증 (실제 API 사용)."""

import os
os.environ.setdefault("PV_TEST", "1")  # 테스트 기록은 data/sessions_test 에 저장
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

T = 180


def errors(at):
    return [e.value for e in at.exception] + [e.value for e in at.error]


at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=T)
at.run()
assert not errors(at), errors(at)
print("[1] 설정 화면 OK — 버튼:", [b.label for b in at.button][:6])

at.button(key="btn_agency").click().run()
at.button(key="btn_v_relay").click().run()     # 세부 수법: 릴레이 사칭
start = next(b for b in at.button if b.label == "훈련 시작")
start.click().run()
at.run()  # need_opening 처리 후 rerun
assert not errors(at), errors(at)
sess = at.session_state["sess"]
print(f"[2] 수법 {sess.scenario}/{sess.variant} 오프닝:", sess.messages[0].text[:80].replace("\n", " / "))

for text in ["네 맞는데요 무슨 일이시죠?", "검찰은 이런 걸로 연락 안 하지 않나요? 대표번호로 직접 확인해볼게요"]:
    for attempt in range(3):  # 외부 API 일시 장애로 턴이 되돌려지면 재전송 (UI의 실패 처리 확인 겸)
        n_before = sess.user_turns
        at.chat_input[0].set_value(text).run()
        if sess.user_turns > n_before:
            break
        print(f"    (일시 장애로 턴 되돌림 → 재전송 {attempt + 1}) {[e.value[:60] for e in at.error]}")
    at.run()
    assert not errors(at), errors(at)
    u = sess.user_messages[-1]
    print(f"[3] '{text[:20]}' → 단계 {u.monitor['stage']} 행동 {u.monitor['actions']} / 상태 {sess.status}")
    if sess.status != "active":
        break

if sess.status == "active":
    next(b for b in at.button if "신고" in b.label).click().run()
    at.run()
assert not errors(at), errors(at)
rep = sess.report
print(f"[4] 리포트: {rep['total']}점 {rep['grade']} {rep['breakdown']} 상태={sess.status}")

for page in ["ui.image_page", "ui.history_page", "ui.criteria_page"]:
    # 페이지를 단독 앱으로 띄워 렌더링 검증 (AppTest는 함수형 st.Page 전환을 지원하지 않음)
    at = AppTest.from_string(
        f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
        f"from ui.components import inject_css; inject_css()\n"
        f"import importlib; importlib.import_module({page!r}).page()\n",
        default_timeout=T,
    )
    at.run()
    assert not errors(at), (page, errors(at))
    print(f"[5] {page} 렌더링 OK")
    if page == "ui.image_page":
        at.button_group[0].set_value("1_택배_스미싱.png").run()
        next(b for b in at.button if "분석" in b.label).click().run()
        at.run()
        assert not errors(at), errors(at)
        print("    이미지 분석 결과:", [m.value for m in at.markdown if "가능성" in m.value or "정상" in m.value][:1])
print("UI 테스트 통과")
