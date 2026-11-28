"""의심 문자 캡처 분석 (VLM) — 3단계 파이프라인.

1) VLM 추출: 이미지에서 본문·발신자·URL·번호·시각 단서를 구조화 추출
2) 규칙 검사: 단축 URL, IP 주소 URL, Web/국제발신, 개인번호를 쓰는 기관 등 결정적 단서
3) RAG + LLM 판정: 유사 사례·대응 요령을 검색해 근거 기반으로 최종 판정
"""

from __future__ import annotations

import re

from core import config, criteria, llm, rag
from core.schemas import ImageExtraction, ImageVerdict

SHORTENERS = ("bit.ly", "han.gl", "me2.kr", "url.kr", "vo.la", "t.ly", "tinyurl", "is.gd", "goo.gl",
              "buly.kr", "c11.kr", "zrr.kr", "t.co", "cutt.ly", "rebrand.ly", "ow.ly", "shorturl")
_INST = r"(검찰|경찰|금융감독원|금감원|법원|국세청|건강보험|은행|카드사|캐피탈|택배|우체국|통운|로지스)"
# 기관·회사를 '자칭'하는 경우만: [OO택배] 같은 머리말, 'OO검찰청 통지', 'OO은행입니다'
SELF_ID_RE = re.compile(rf"\[[^\]]*{_INST}[^\]]*\]|{_INST}\S*\s*(입니다|통지|안내|에서\s*알려)")


def rule_checks(ex: ImageExtraction) -> list[str]:
    flags = []
    text = ex.extracted_text + " " + ex.sender
    for u in ex.urls:
        low = u.lower()
        if any(s in low for s in SHORTENERS):
            flags.append(f"단축 URL 사용: {u} — 실제 목적지를 숨길 수 있음")
        if re.search(r"https?://\d{1,3}(\.\d{1,3}){3}", low):
            flags.append(f"IP 주소로 된 링크: {u} — 정상 기관은 거의 쓰지 않음")
        if re.search(r"\.(xyz|top|icu|shop|click|live|buzz|cyou|monster)(/|$)", low):
            flags.append(f"스팸에 자주 쓰이는 도메인: {u}")
    if "국제발신" in text or "해외발신" in text:
        flags.append("국제발신 표시 — 국내 기관·업체를 사칭하면서 해외에서 발송")
    if "Web발신" in text and ex.urls:
        flags.append("Web발신 + 링크 — 대량 발송 문자에 링크가 포함됨")
    personal_phone = any(re.match(r"^\+?82?\s?0?1[016789]", p.replace("-", "")) or p.startswith("010")
                         for p in ex.phone_numbers + [ex.sender])
    if personal_phone and SELF_ID_RE.search(text):
        flags.append("기관·회사라고 하면서 개인 휴대폰 번호로 연락")
    if ex.accounts:
        flags.append(f"메시지에 계좌번호 포함: {', '.join(ex.accounts)}")
    return flags


# 공식 도메인 (평가에서 정부24 정상 안내를 기관 사칭으로 오판한 사례 → 안전 사실로 판정에 제공)
OFFICIAL_SUFFIXES = (".go.kr", ".gov.kr")
OFFICIAL_HOSTS = {"gov.kr", "fss.or.kr", "kisa.or.kr", "nhis.or.kr", "epost.kr"}


def _host(u: str) -> str:
    h = re.sub(r"^https?://", "", u.strip().lower()).split("/")[0].split("?")[0]
    return h[4:] if h.startswith("www.") else h


def safe_checks(ex: ImageExtraction) -> list[str]:
    facts = []
    hosts = [_host(u) for u in ex.urls]
    official = [h for h in hosts if h in OFFICIAL_HOSTS or h.endswith(OFFICIAL_SUFFIXES)]
    if hosts and len(official) == len(hosts):
        facts.append(f"메시지 속 주소가 모두 공식 기관 도메인임: {', '.join(official)} "
                     "(비슷하게 흉내 낸 주소가 아니라 정확히 일치)")
    return facts


def extract(image: bytes, mime_type: str) -> tuple[ImageExtraction, list[str]]:
    """1) VLM 추출 + 2) 규칙 검사 — UI가 판정 전에 먼저 보여줄 수 있도록 분리."""
    ex = llm.generate_structured(
        "vision",
        [llm.image_part(image, mime_type),
         "이 스크린샷 속 메시지를 분석용으로 정확히 추출하세요. 본문은 줄바꿈까지 그대로 옮겨 적으세요."],
        ImageExtraction,
    )
    return ex, rule_checks(ex)


def analyze(image: bytes, mime_type: str) -> dict:
    ex, flags = extract(image, mime_type)
    return judge(ex, flags)


def judge(ex: ImageExtraction, flags: list[str]) -> dict:
    """3) RAG + 판정. 로컬 모델(CPU)에서는 참고 자료를 줄여 입력·출력을 짧게 유지."""
    local = config.PROVIDER == "ollama"
    retriever = rag.get_retriever()
    query = ex.extracted_text[:500] or "의심 문자"
    cases = retriever.search_mixed(query, [(("case",), "fss", 2 if local else 3)])
    guides = retriever.search_mixed(query + " 대처법", [(("guide",), "fss", 1), (("guide",), "seed", 1)])
    case_chars, guide_chars = (250, 300) if local else (400, 500)
    prompt = f"""다음은 사용자가 받은 메시지 스크린샷에서 추출한 정보입니다. 피싱(스미싱) 가능성을 판정하세요.

[추출 정보]
유형: {ex.message_type} / 발신자: {ex.sender or '(표시 없음)'}
본문:
{ex.extracted_text}
URL: {ex.urls} / 전화번호: {ex.phone_numbers} / 계좌: {ex.accounts}
시각 단서: {ex.visual_cues}

[규칙 기반 검사 결과 (확정 사실)]
{chr(10).join('- ' + f for f in flags) or '- 해당 없음'}

[규칙 기반 안전 확인 (확정 사실)]
{chr(10).join('- ' + f for f in safe_checks(ex)) or '- 해당 없음'}

[의심 신호 ID]
{criteria.signals_text()}

[유사 사례]
{rag.format_docs(cases, case_chars)}

[대응 요령]
{rag.format_docs(guides, guide_chars)}

지침: 정상 메시지일 가능성도 공정하게 검토하세요(예: 링크가 없는 단순 배송 알림, 본인이 요청한 인증번호).
확률 기준: 70 이상=사기 가능성 높음, 30~69=주의 필요, 30 미만=정상으로 보임.
"""
    verdict = llm.generate_structured("vision", prompt, ImageVerdict, system="당신은 금융사기 분석 전문가입니다.")
    # 판정 라벨을 확률과 일치시키기 (일관성 보정)
    p = verdict.scam_probability
    verdict.verdict = "사기 가능성 높음" if p >= 70 else ("주의 필요" if p >= 30 else "정상으로 보임")
    return {
        "extraction": ex.model_dump(),
        "rule_flags": flags,
        "verdict": verdict.model_dump(),
        "cases": [{"id": d.id, "title": d.title, "source": d.source, "url": d.meta.get("url", "")} for d, _ in cases],
        "guides": [{"id": d.id, "title": d.title, "source": d.source, "url": d.meta.get("url", "")}
                   for d, _ in guides],
    }
