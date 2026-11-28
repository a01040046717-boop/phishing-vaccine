"""제공자 공통 형식 변환 단위 테스트 (API 호출 없음)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import llm, ollama_llm  # noqa: E402

turns = llm.to_contents([("user", "시작"), ("model", "엄마 나야"), ("user", "누구세요?")])
g = llm._g(turns)
assert [c.role for c in g] == ["user", "model", "user"] and g[1].parts[0].text == "엄마 나야"
img = llm.image_part(b"\x89PNG", "image/png")
g2 = llm._g([img, "설명해줘"])
assert g2[1] == "설명해줘" and g2[0].inline_data.mime_type == "image/png"
assert llm._g("plain") == "plain"
print("[OK] Gemini 변환")

m = ollama_llm._messages(turns, "시스템")
assert [x["role"] for x in m] == ["system", "user", "assistant", "user"]
m2 = ollama_llm._messages([img, "설명해줘"], None)
assert m2[0]["images"] and m2[0]["content"] == "설명해줘"
print("[OK] Ollama 변환")
print("Ollama 상태:", ollama_llm.status())
