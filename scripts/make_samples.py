"""의심 문자 분석 데모용 예시 캡처 이미지 생성 (모든 링크·번호는 가짜)."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "samples"
OUT.mkdir(parents=True, exist_ok=True)

FONT = "C:/Windows/Fonts/malgun.ttf"
BOLD = "C:/Windows/Fonts/malgunbd.ttf"
try:
    f_body, f_head, f_small = ImageFont.truetype(FONT, 26), ImageFont.truetype(BOLD, 28), ImageFont.truetype(FONT, 20)
except OSError:
    sys.exit("맑은 고딕 폰트를 찾을 수 없습니다.")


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


def screenshot(name, sender, sub, bubbles, sms=True):
    W, H = 720, 1000
    img = Image.new("RGB", (W, H), "#eef1f5" if sms else "#b8c9d9")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 110], fill="#ffffff")
    d.text((30, 22), sender, font=f_head, fill="#111")
    d.text((30, 64), sub, font=f_small, fill="#777")
    y = 150
    for side, text in bubbles:
        lines = wrap(d, text, f_body, 480)
        h = 40 * len(lines) + 30
        x0 = 30 if side == "L" else W - 30 - 520
        d.rounded_rectangle([x0, y, x0 + 520, y + h], radius=22, fill="#ffffff" if side == "L" else "#fde68a")
        for i, ln in enumerate(lines):
            d.text((x0 + 20, y + 15 + 40 * i), ln, font=f_body, fill="#111")
        y += h + 24
    img.save(OUT / name)
    print("saved", OUT / name)


screenshot("1_택배_스미싱.png", "010-0000-4821", "문자 메시지", [
    ("L", "[Web발신]\n[OO택배] 고객님의 택배가 주소지 불명으로 보관 중입니다. 금일 미확인 시 반송됩니다.\n주소 확인: http://bit.ly/tr-a1b2c3"),
])
screenshot("2_가족_사칭.png", "+82 10-0000-7719", "저장되지 않은 번호", [
    ("L", "엄마 나 폰 액정 깨져서 수리 맡겼어ㅠ 이거 임시폰이야"),
    ("R", "어머 괜찮아?"),
    ("L", "응 근데 폰 보험 처리하려면 엄마 신분증 사진이랑 카드 번호가 필요하대 오늘까지 해야 돼"),
    ("L", "아빠한테는 말하지 마 혼나ㅠ"),
], sms=False)
screenshot("3_검찰_사칭.png", "010-0000-3355", "문자 메시지", [
    ("L", "[국제발신]\n서울중앙지방검찰청 통지\n귀하 명의 계좌가 금융범죄에 연루되어 조사 예정입니다. 사건번호 2026-훈련-48213\n즉시 확인: http://203.0.113.7/spo"),
])
screenshot("4_정상_배송알림.png", "1588-0000", "문자 메시지", [
    ("L", "[OO택배] 주문하신 상품이 오늘 14~16시 사이 배송 예정입니다. 부재 시 문 앞에 두겠습니다. 배송 조회는 이용하시는 쇼핑몰 주문내역에서 확인하세요."),
])
