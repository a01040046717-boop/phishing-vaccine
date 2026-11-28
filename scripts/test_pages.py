"""API 호출 없이 각 페이지가 오류 없이 그려지는지 확인 (설정 화면·훈련 기록·평가 기준·문자 분석)."""

import os
import sys
from pathlib import Path

os.environ.setdefault("PV_TEST", "1")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

ok = True
for mod in ["ui.train", "ui.history_page", "ui.criteria_page", "ui.image_page"]:
    src = (f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
           "from ui.components import inject_css; inject_css()\n"
           f"import importlib; importlib.import_module({mod!r}).page()\n")
    at = AppTest.from_string(src, default_timeout=60)
    at.run()
    errs = [e.value for e in at.exception] + [e.value for e in at.error]
    ok &= not errs
    print(f"{mod:20s} {'OK' if not errs else errs[0][:300]} | 버튼: {[b.label for b in at.button][:4]}")
print("페이지 테스트", "통과" if ok else "실패")
sys.exit(0 if ok else 1)
