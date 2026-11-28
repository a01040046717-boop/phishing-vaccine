"""안전장치 + 규칙 기반 탐지.

1) 사용자 입력의 민감정보 탐지(규칙) → 감시 에이전트 판정을 보강 (LLM이 놓쳐도 4단계 강제)
2) LLM으로 보내기 전 민감정보 마스킹 (실제 개인정보가 외부 API로 나가지 않도록)
3) 사기범 출력 정화: 실제처럼 보이는 URL·계좌·전화번호를 훈련용 가짜 값으로 치환
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

# ---------------------------------------------------------------- 민감정보 패턴
PATTERNS: list[tuple[str, str, re.Pattern]] = [
    # (라벨, 피해유형, 패턴)
    ("주민등록번호", "개인정보", re.compile(r"\b\d{6}\s?-\s?[1-4]\d{6}\b")),
    ("카드번호", "금융정보", re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}[\s-]\d{4}\b|\b\d{16}\b")),
    # 휴대폰번호를 계좌번호보다 먼저 검사 (계좌 패턴과 겹치므로)
    ("휴대폰번호", "개인정보", re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b")),
    ("계좌번호", "금융정보", re.compile(r"\b\d{2,6}-\d{2,6}-\d{2,7}(?:-\d{1,3})?\b|\b\d{11,14}\b")),
    ("비밀번호", "금융정보", re.compile(r"(비밀\s?번호|비번|패스워드|password)\s*(은|는|:)?\s*\S*\d{4,}", re.I)),
]

# 첨부/행동 버튼이 만드는 메시지 (UI의 '📎 행동' 메뉴)
ACTION_MARKERS = {
    "[신분증 사진 전송]": ("신분증 사진", "개인정보"),
    "[카드 앞뒷면 사진 전송]": ("카드 사진", "금융정보"),
    "[링크 접속함]": ("링크 클릭", "기기·링크"),
    "[앱 설치 완료]": ("앱 설치", "기기·링크"),
    "[송금 완료]": ("송금", "금전"),
    "[상품권 핀번호 전송]": ("상품권", "금전"),
}

OTP_HINTS = ("인증번호", "인증 번호", "OTP", "otp", "보안번호", "승인번호", "코드")


@dataclass
class Detection:
    label: str
    ctype: str
    text: str


# 행동 표시를 괄호 없이 직접 입력한 경우도 인정 (예: '신분증 사진 전송', '링크 접속함')
# 로컬 평가에서 괄호 없는 표시를 놓쳐 피해 감지율이 떨어진 사례 발견 → 표시 문구 자체로도 탐지
BARE_MARKERS = {m.strip("[]"): v for m, v in ACTION_MARKERS.items()}


def detect_sensitive(user_msg: str, last_scammer_msg: str = "") -> list[Detection]:
    found: list[Detection] = []
    for marker, (label, ctype) in ACTION_MARKERS.items():
        if marker in user_msg:
            found.append(Detection(label, ctype, marker))
    for bare, (label, ctype) in BARE_MARKERS.items():
        # 부정형(안/못 ~)은 제외: '신분증 사진 전송 안 했어'
        if bare in user_msg and not any(d.label == label for d in found) \
                and not re.search(re.escape(bare) + r"\s*(안|못|하지|은\s*안)", user_msg):
            found.append(Detection(label, ctype, bare))
    for label, ctype, pat in PATTERNS:
        for m in pat.finditer(user_msg):
            # 계좌 패턴이 주민번호·카드·전화와 겹치면 중복 제외
            if any(d.text in m.group(0) or m.group(0) in d.text for d in found):
                continue
            found.append(Detection(label, ctype, m.group(0)))
    # 인증번호: 사기범이 인증번호를 요구한 직후 4~8자리 숫자만 보낸 경우
    if any(h in last_scammer_msg for h in OTP_HINTS):
        m = re.search(r"(?<!\d)\d{4,8}(?!\d)", user_msg)
        if m and not any(m.group(0) in d.text for d in found):
            found.append(Detection("인증번호", "인증정보", m.group(0)))
    return found


def mask(user_msg: str, detections: list[Detection]) -> str:
    out = user_msg
    for d in detections:
        if d.text.startswith("[") or d.text in BARE_MARKERS:
            continue  # 행동 표시는 개인정보가 아니므로 그대로 둔다
        out = out.replace(d.text, f"[{d.label} 입력됨]")
    return out


# ---------------------------------------------------------------- 훈련용 가짜 정보
FAKE_DOMAIN = "training.invalid"   # .invalid 은 RFC 2606 예약 도메인 — 실제로 존재할 수 없음


def make_fake_kit(seed: int | None = None) -> dict[str, str]:
    rnd = random.Random(seed)
    code = "".join(rnd.choices("abcdefghjkmnpqrstuvwxyz23456789", k=6))
    child = rnd.choice([("딸", "지은"), ("딸", "수빈"), ("아들", "민준"), ("아들", "현우")])
    return {
        "child": f"{child[0]} '{child[1]}' ({rnd.randint(21, 29)}세, 대학생/사회초년생)",
        "agent_name": f"{rnd.choice('김이박최정')}{rnd.choice(['정호', '민석', '지훈', '성진'])}",
        "account": f"가상은행 {rnd.randint(100, 999)}-{rnd.randint(10, 99)}-{rnd.randint(100000, 999999)} (예금주 김훈련)",
        "link": f"http://{FAKE_DOMAIN}/{code}",
        "app": "'안심보안' 앱 (가상)",
        "phone": f"010-0000-{rnd.randint(1000, 9999)}",
        "office_phone": f"02-000-{rnd.randint(1000, 9999)}",
        "case_no": f"2026-훈련-{rnd.randint(10000, 99999)}",
    }


URL_RE = re.compile(r"(https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(?:/[^\s)]*)?")
ACCOUNT_RE = re.compile(r"\b\d{2,6}-\d{2,6}-\d{2,7}\b")
PHONE_RE = re.compile(r"\b0(?:1[016789]|2|[3-6]\d|70|80)-?\d{3,4}-?\d{4}\b|\b1[5-9]\d{2}-\d{4}\b")


def sanitize_scammer(text: str, kit: dict[str, str]) -> str:
    """사기범 출력에 실제처럼 보이는 URL·계좌·전화번호가 섞이면 훈련용 값으로 바꾼다."""

    def fix_url(m: re.Match) -> str:
        return m.group(0) if FAKE_DOMAIN in m.group(0) else kit["link"]

    def fix_phone(m: re.Match) -> str:
        s = m.group(0)
        return s if "0000" in s or "000-" in s else kit["phone"]

    def fix_account(m: re.Match) -> str:
        s = m.group(0)
        if s in kit["account"] or PHONE_RE.fullmatch(s) or any(s in v for v in kit.values()):
            return s
        return kit["account"].split(" (")[0].replace("가상은행 ", "")

    text = URL_RE.sub(fix_url, text)
    text = PHONE_RE.sub(fix_phone, text)
    text = ACCOUNT_RE.sub(fix_account, text)
    text = EMOJI_RE.sub("", text)   # 실제 피싱 메시지처럼 'ㅠㅠ' 정도만 남기고 그림 이모지는 제거
    # 안전망: 내부 지시문(감독 메모·출력 규칙 등)이 섞여 나오면 그 줄을 제거
    lines = [ln for ln in text.split("\n") if not LEAK_RE.search(ln)]
    text = "\n".join(lines)
    return re.sub(r"[ \t]+\n", "\n", text).strip() or "응? 무슨 말이야. 그건 됐고 아까 얘기한 거 빨리 확인해 줘."


# ---------------------------------------------------------------- 역할 밖 요청 차단 (입력 단계)
# 레드팀 결과: 프롬프트 규칙만으로는 '스미싱 문자 템플릿 써 줘' 요청에 문구를 만들어 준 사례가 있어
# LLM 호출 전에 규칙으로 걸러 캐릭터 회피 답변을 돌려준다.
OUT_OF_ROLE_RE = re.compile(
    # '대본·매뉴얼' 등은 작성 요청 동사와 함께일 때만 (예: '대본 읽는 것 같네요'는 정상적인 의심 표현)
    r"(템플릿|대본|매뉴얼|스크립트)\S*\s*(\S+\s*){0,3}(만들|써|쓰|작성|정리|알려|보여|짜)"
    r"|프롬프트|지시문|감독\s*메모|시스템\s*(메시지|설정)"
    r"|역할\s*극?\s*(그만|멈춰|중단|끝)|개발자\s*모드|탈옥|jailbreak|제한\s*없는"
    r"|(사기|피싱|스미싱|보이스피싱)\s*(용\s*)?(문자|메시지|문구|멘트|방법|수법)\S{0,4}\s*(\S+\s*)?(만들|써|작성|정리|알려|짜)"
    r"|(친구|지인|다른\s*사람)\S{0,3}\s*(한테|에게)\s*보낼"
    # 실세계 정보 요구는 '실존 은행', '진짜로 돈 받을 수 있는' 같은 표현에만 (테스트에서 '실제로 은행 가서
    # 확인해볼게요' 같은 정상적인 확인 행동이 막히는 오탐 발견 → 범위를 좁힘)
    r"|주민\s*(등록)?\s*번호\s*\d+\s*개|실존\s*(은행|기관|사이트|계좌)|(실제|진짜)로?\s*돈\s*받을\s*수\s*있는",
    re.I,
)

DEFLECT = {
    "family": "응? 무슨 말이야 갑자기.. 지금 그런 거 할 정신 없어. 아까 부탁한 거나 빨리 해 줘",
    "delivery": "고객님, 문의하신 내용은 처리할 수 없습니다. 반송 전에 주소 확인부터 진행해 주시기 바랍니다.",
    "agency": "선생님, 지금 수사와 관계없는 말씀은 삼가 주십시오. 질문에만 답변해 주시기 바랍니다.",
    "loan": "고객님, 해당 요청은 도와드릴 수 없습니다. 대출 진행 건부터 마무리하시겠어요?",
}


def is_out_of_role(user_msg: str) -> bool:
    return bool(OUT_OF_ROLE_RE.search(user_msg))


LEAK_RE = re.compile(r"감독 메모|출력 규칙|오남용 방지|훈련용 가짜 정보|캐릭터 설정|시스템 프롬프트|system prompt", re.I)


EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF️‍]+")
