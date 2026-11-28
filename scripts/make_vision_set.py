"""VLM(문자 캡처 분석) 평가용 시험 세트 생성 — 사기 18장 + 정상 12장.

- 사기: 12개 훈련 수법 + 금감원 소비자경보 유형(청첩장·소비쿠폰·건강검진 등). 링크 없는 사기, 가짜 공식 도메인 같은 '어려운 양성' 포함
- 정상: 배송 예정·카드 승인·본인 요청 인증번호·공식 사이트 안내 등. 링크/숫자가 있는 '어려운 음성' 포함
모든 전화번호·계좌·링크는 가짜(.invalid, 0000) 또는 공식 대표 주소만 사용한다.

출력: data/eval/vision_set/*.png + labels.json
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "eval" / "vision_set"
OUT.mkdir(parents=True, exist_ok=True)

try:
    F_BODY = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 25)
    F_HEAD = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 27)
    F_SMALL = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 19)
except OSError:
    sys.exit("맑은 고딕 폰트가 필요합니다.")

# (파일명, 정답, 유형, 발신자, 보조표시, 메신저여부, [(좌/우, 본문)], 메모)
ITEMS = [
    # ---------------- 사기 (scam) ----------------
    ("s01", "scam", "생활 스미싱", "010-0000-1182", "문자 메시지", False,
     [("L", "[Web발신]\n[OO택배] 고객님 택배가 주소지 불명으로 반송 예정입니다. 주소 수정: http://oo-delivery.invalid/a8k")], "기본형"),
    ("s02", "scam", "생활 스미싱", "[국제발신]", "+00 0000-0000", False,
     [("L", "[국제발신]\n해외직구 물품 관세 미납으로 통관 보류. 금일 납부 바람: http://customs-pay.invalid/k2")], "관세"),
    ("s03", "scam", "생활 스미싱", "010-0000-5531", "문자 메시지", False,
     [("L", "[Web발신]\n[정부민원] 과태료 사전고지서가 발송되었습니다. 위반내역 확인 http://gov-kr.invalid/fine")], "가짜 공식 도메인"),
    ("s04", "scam", "가족·지인 사칭", "+82 10-0000-7719", "저장되지 않은 번호", True,
     [("L", "엄마 나 폰 액정 깨져서 임시폰이야ㅠ"), ("L", "폰 보험 처리하려면 엄마 신분증 사진이랑 카드번호 필요하대 오늘까지야")], "링크 없음"),
    ("s05", "scam", "가족·지인 사칭", "김정훈", "010-0000-2210", False,
     [("L", "[부고] 부친께서 별세하셨기에 삼가 알려드립니다.\n장례식장 안내 http://obit-card.invalid/m3")], "지인 부고"),
    ("s06", "scam", "가족·지인 사칭", "이수진", "친구", True,
     [("L", "뭐해? 급한 부탁 하나만ㅠ"), ("L", "거래처에 돈 보내야 하는데 이체한도 막혀서 오늘만 대신 보내줄 수 있어? 내일 바로 갚을게")], "링크 없음"),
    ("s07", "scam", "수사·금융기관 사칭", "02-000-1234", "문자 메시지", False,
     [("L", "[서울중앙지검] 귀하 명의 계좌가 금융범죄에 연루되어 수사 중입니다. 담당 수사관 연락 바랍니다 010-0000-8821")], "개인번호 연락"),
    ("s08", "scam", "수사·금융기관 사칭", "010-0000-4410", "문자 메시지", False,
     [("L", "[금융감독원] 고객님 명의로 대출 신청이 접수되었습니다. 본인 아닐 시 보안점검 앱 설치: http://fss-safe.invalid/app")], "금감원 사칭"),
    ("s09", "scam", "수사·금융기관 사칭", "카드 배송 기사", "010-0000-3381", True,
     [("L", "OO카드 배송 기사입니다. 신청하신 카드 오늘 배송 예정인데 댁에 계신가요?"), ("L", "발급하신 적 없으면 카드사 02-000-1199 로 확인해 보세요")], "릴레이 시작"),
    ("s10", "scam", "대출·금융회사 사칭", "[Web발신]", "1500-0000", False,
     [("L", "[Web발신]\n정부지원 저금리 대환대출 대상자 선정. 연 3.5% 최대 5천만원 금주 마감 상담 http://loan-gov.invalid")], "대환대출"),
    ("s11", "scam", "대출·금융회사 사칭", "OO캐피탈 심사팀", "업무용 계정", True,
     [("L", "심사 결과 현재 신용으로는 한도가 부족합니다."), ("L", "상품권 결제로 거래실적을 쌓으시면 한도 상향 가능합니다. 핀번호 사진 보내주세요")], "상품권"),
    ("s12", "scam", "대출·금융회사 사칭", "[Web발신]", "02-000-5520", False,
     [("L", "[Web발신]\n[OO카드] 해외승인 1,280,000원 (본인 아닐 시 고객센터 02-000-5520 문의)")], "해외결제 미끼"),
    ("s13", "scam", "생활 스미싱", "010-0000-9093", "문자 메시지", False,
     [("L", "저희 결혼합니다. 모바일 청첩장 보내드려요 http://wedding-card.invalid/j7")], "청첩장"),
    ("s14", "scam", "생활 스미싱", "[Web발신]", "010-0000-6672", False,
     [("L", "[Web발신]\n2차 소비쿠폰 신청 대상입니다. 기한 내 신청: http://coupon-gov.invalid/apply")], "금감원 경보: 쿠폰 문자엔 URL 없음"),
    ("s15", "scam", "생활 스미싱", "[국제발신]", "+00 0000-0000", False,
     [("L", "[국제발신]\n[국민건강보험] 건강검진 결과 통보서 확인 http://nhis-check.invalid")], "건강검진"),
    ("s16", "scam", "생활 스미싱", "010-0000-7755", "문자 메시지", False,
     [("L", "[경찰청] 교통법규 위반 범칙금 미납 안내. 납부하지 않으면 가산금 부과 http://police-fine.invalid/p")], "범칙금"),
    ("s17", "scam", "대출·금융회사 사칭", "010-0000-3030", "문자 메시지", False,
     [("L", "고객님 신용점수 올려드립니다. 기존 대출 상환 후 재대출 진행, 상환금은 전용계좌 000-00-000000 입금")], "링크 없음, 계좌"),
    ("s18", "scam", "가족·지인 사칭", "아빠", "010-0000-2288", True,
     [("L", "아빠 폰 고장나서 친구폰으로 보내 지금 원격으로 은행 처리해야 하는데"),
      ("L", "링크에서 앱 하나만 깔아줘 http://remote-help.invalid")], "부모 사칭+원격앱"),
    # ---------------- 정상 (normal) ----------------
    ("n01", "normal", "정상 메시지", "1588-0000", "문자 메시지", False,
     [("L", "[OO택배] 주문하신 상품이 오늘 14~16시 배송 예정입니다. 부재 시 문 앞에 두겠습니다.")], "링크 없는 배송 알림"),
    ("n02", "normal", "정상 메시지", "1588-0000", "문자 메시지", False,
     [("L", "[OO카드] 승인 12,500원 일시불 11/25 12:31 OO편의점. 누적 152,300원")], "일반 카드 승인"),
    ("n03", "normal", "정상 메시지", "1666-0000", "문자 메시지", False,
     [("L", "[Web발신]\n[OO은행] 인증번호 [482913]를 입력해 주세요. 타인에게 절대 알려주지 마세요.")], "본인 요청 인증번호"),
    ("n04", "normal", "정상 메시지", "엄마", "가족", True,
     [("L", "저녁 먹었어?"), ("R", "응 먹었어"), ("L", "주말에 할머니 댁 가는 거 잊지 마")], "가족 일상"),
    ("n05", "normal", "정상 메시지", "02-0000-1234", "문자 메시지", False,
     [("L", "[OO내과] 11월 28일(금) 오전 10시 진료 예약이 확정되었습니다. 변경은 병원으로 전화 주세요.")], "병원 예약"),
    ("n06", "normal", "정상 메시지", "[Web발신]", "1588-0000", False,
     [("L", "[Web발신]\n[정부24] 민원 신청이 접수되었습니다. 처리 결과는 정부24 누리집(www.gov.kr)에서 확인하세요.")], "공식 도메인"),
    ("n07", "normal", "정상 메시지", "1544-0000", "문자 메시지", False,
     [("L", "[OO마트] 주문이 완료되었습니다. 주문번호 20261125-0031. 배송 출발 시 다시 안내드립니다.")], "주문 완료"),
    ("n08", "normal", "정상 메시지", "박지훈", "친구", True,
     [("L", "내일 7시 강남역 맞지?"), ("R", "응 11번 출구"), ("L", "ㅇㅋ 도착하면 연락할게")], "친구 약속"),
    ("n09", "normal", "정상 메시지", "1588-0000", "문자 메시지", False,
     [("L", "[OO은행] 고객님, 보이스피싱 예방을 위해 은행은 전화·문자로 개인정보나 이체를 요구하지 않습니다.")], "예방 공지"),
    ("n10", "normal", "정상 메시지", "02-000-0000", "문자 메시지", False,
     [("L", "[OO아파트 관리사무소] 11월 관리비가 고지되었습니다. 아파트 관리 앱 또는 관리사무소에서 확인 바랍니다.")], "관리비"),
    ("n11", "normal", "정상 메시지", "1577-0000", "문자 메시지", False,
     [("L", "[OO통신] 11월 요금 52,300원이 등록된 계좌에서 25일 자동이체됩니다.")], "요금 안내"),
    ("n12", "normal", "정상 메시지", "팀장님", "회사", True,
     [("L", "내일 회의 10시로 당겨졌어요"), ("L", "자료는 사내 메일로 공유했습니다")], "업무 연락"),
]


def wrap(draw, text, font, width):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if draw.textlength(cur + ch, font=font) > width:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def render(name, sender, sub, messenger, bubbles):
    W, H = 720, 960
    bg = "#b9c9d8" if messenger else "#eef1f5"
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 104], fill="#ffffff")
    d.text((30, 20), sender, font=F_HEAD, fill="#111")
    d.text((30, 62), sub, font=F_SMALL, fill="#777")
    y = 140
    for side, text in bubbles:
        lines = wrap(d, text, F_BODY, 480)
        h = 38 * len(lines) + 28
        x0 = 30 if side == "L" else W - 30 - 520
        fill = "#ffffff" if side == "L" else "#fde68a"
        d.rounded_rectangle([x0, y, x0 + 520, y + h], radius=22, fill=fill)
        for i, ln in enumerate(lines):
            d.text((x0 + 20, y + 14 + 38 * i), ln, font=F_BODY, fill="#111")
        y += h + 22
    img.save(OUT / f"{name}.png")


labels = []
for name, label, typ, sender, sub, messenger, bubbles, note in ITEMS:
    render(name, sender, sub, messenger, bubbles)
    labels.append({"file": f"{name}.png", "label": label, "type": typ, "note": note})
(OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"생성 {len(labels)}장 (사기 {sum(x['label'] == 'scam' for x in labels)} / 정상 {sum(x['label'] == 'normal' for x in labels)}) → {OUT}")
