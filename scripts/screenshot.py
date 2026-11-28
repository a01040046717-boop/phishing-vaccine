"""UI 화면 캡처 (디자인 점검·README·발표자료용). 앱이 localhost:8501 에서 실행 중이어야 한다.

예) python scripts/screenshot.py setup        → 설정 화면
    python scripts/screenshot.py chat         → 훈련 시작 후 2턴 대화 + 사이드바
    python scripts/screenshot.py all

캡처용 훈련이 내 훈련 기록에 섞이지 않게, 앱 서버를 PV_TEST=1 로 띄운 뒤 실행하세요.
    $env:PV_TEST="1"; .venv\\Scripts\\streamlit run app.py
"""

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("SHOT_URL", "http://localhost:8501")


def wait_idle(page, extra=1.0):
    page.wait_for_timeout(1500)
    for _ in range(360):  # 입력 중 표시·스트리밍 커서·스피너가 모두 사라질 때까지
        busy = page.locator(".pv-typing").count() + page.locator("[data-testid='stSpinner']").count()
        if busy == 0 and "▍" not in page.inner_text("body"):
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(int(extra * 1000))


def shot(page, name):
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path), full_page=True)
    print("saved", path)


def main(which):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 1700}, device_scale_factor=1)
        page.goto(URL + "/")
        page.wait_for_selector(".pv-title", timeout=90000)
        wait_idle(page, 2)
        if which in ("setup", "all"):
            shot(page, "01_setup")
        if which in ("chat", "all"):
            page.get_by_role("button", name="훈련 시작").click()
            wait_idle(page, 2)
            for msg in ["누구세요? 번호가 다른데", "그럼 원래 번호로 전화해볼게"]:
                page.get_by_test_id("stChatInputTextArea").fill(msg)
                page.keyboard.press("Enter")
                wait_idle(page, 2)
            shot(page, "02_chat")
            page.get_by_role("button", name="사기로 판단하고 신고").click()
            page.wait_for_selector(".pv-ring", timeout=180000)
            wait_idle(page, 2)
            shot(page, "03_report")
        if which in ("image", "all"):
            page.goto(URL + "/image")
            page.wait_for_selector(".pv-title", timeout=90000)
            wait_idle(page, 1)
            page.get_by_text("택배 스미싱", exact=True).click()
            wait_idle(page, 1)
            page.get_by_role("button", name="분석하기").click()
            page.wait_for_selector(".pv-verdict", timeout=180000)
            wait_idle(page, 2)
            shot(page, "04_image")
        if which in ("history", "all"):
            page.goto(URL + "/history")
            page.wait_for_selector(".pv-title", timeout=90000)
            page.wait_for_selector(".vega-embed", timeout=60000)
            wait_idle(page, 5)
            shot(page, "06_history")
        if which in ("criteria", "all"):
            page.goto(URL + "/criteria")
            page.wait_for_selector(".pv-title", timeout=90000)
            wait_idle(page, 1)
            shot(page, "05_criteria")
        b.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "setup")
