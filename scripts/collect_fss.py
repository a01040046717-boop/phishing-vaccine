"""금융감독원 '보이스피싱지킴이' 공개 자료 수집 → RAG 지식베이스(data/knowledge/fss.jsonl).

수집 대상 (robots.txt 허용 경로만, 요청 간 지연):
  1) 피해사례 게시판 (B0000059)  — 본문 + 첨부 HWPX/PDF 상세 사례
  2) 소비자경보 게시판 (B0000175) — 피싱·사칭·스미싱·대출빙자 관련 경보만 필터
  3) 정적 안내 페이지          — 주요 사기유형, 예방요령, 피해 시 대처방법, 주요 연락처

실행:  .venv\\Scripts\\python -I -X utf8 scripts\\collect_fss.py [--case-pages 10 --alert-pages 15]
"""

from __future__ import annotations

import argparse
import html as htmllib
import io
import json
import re
import time
import zipfile
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "knowledge" / "fss.jsonl"
MANIFEST = ROOT / "data" / "knowledge" / "fss_manifest.json"
FILE_CACHE = ROOT / "data" / "cache" / "fss_files"     # 첨부 원본 (git 제외)
BASE = "https://www.fss.or.kr"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/130.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}
DISALLOW = ("/bos/", "/upload/", "/fss/cvpl/stepNotice/", "/fss/cvpl/extincNotice/")  # robots.txt
DELAY = 0.8

STATIC_PAGES = [
    ("주요 사기유형", "/fss/main/contents.do?menuNo=200565", "case"),
    ("전기통신금융사기 정의", "/fss/main/contents.do?menuNo=200354", "case"),   # 용어 정의 — 대처법 아님
    ("예방요령", "/fss/main/contents.do?menuNo=200364", "guide"),
    ("피해 시 대처방법", "/fss/main/contents.do?menuNo=200365", "guide"),
    ("피싱피해 시 주요 연락처", "/fss/main/contents.do?menuNo=200366", "guide"),
    ("주요제도 안내", "/fss/main/contents.do?menuNo=200567", "guide"),
]
# 피싱과 무관한 금융사기(유사수신·불법광고·투자사기 등) 제외 — 단, 제목에 피싱/사칭이 있으면 유지
OFFTOPIC = re.compile(r"유사수신|불법금융광고|불법\s*금융\s*광고|불법금융투자|투자|코인|가상자산|광고행위|과장광고|서민금융상품")
# '대출'(대출빙자형), '금융감독원'(기관 사칭 경보)이 제목에 있으면 투자·가상자산 단어가 있어도 유지
PHISHING_CORE = re.compile(r"피싱|사칭|스미싱|큐싱|사기전화|전화금융사기|메신저|대출|금융감독원|금감원|명의도용|개인정보")


def relevant(title: str) -> bool:
    return bool(PHISHING_CORE.search(title)) or not OFFTOPIC.search(title)


ALERT_KEYWORDS = re.compile(r"피싱|사칭|스미싱|대출빙자|대환대출|문자|메신저|택배|수사|검찰|사기범|가족|지인|명의도용|개인정보 유출|악성앱|원격")

SCENARIO_KEYWORDS = {
    "family": r"자녀|딸|아들|엄마|아빠|가족|지인|메신저|카카오톡|카톡|액정|임시폰|휴대폰 고장",
    "delivery": r"택배|배송|스미싱|문자메시지|URL|링크|청첩장|부고|악성앱|주소지",
    "agency": r"검찰|검사|경찰|수사|금융감독원|금감원|법원|구속|안전계좌|기관사칭|명의도용",
    "loan": r"대출|저금리|대환|상환|캐피탈|저축은행|신용등급|보증보험",
}
GUIDE_HINTS = re.compile(r"유의사항|대응요령|예방|하시기 바랍니다|하세요|신고|지급정지|연락처|1332|112")

session = requests.Session()
session.headers.update(HEADERS)


# ---------------------------------------------------------------- 공통
def fetch(path: str) -> requests.Response:
    assert not any(path.startswith(d) for d in DISALLOW), f"robots.txt 금지 경로: {path}"
    time.sleep(DELAY)
    r = session.get(BASE + path, timeout=30)
    r.raise_for_status()
    return r


def soup(path: str) -> BeautifulSoup:
    return BeautifulSoup(fetch(path).content.decode("utf-8", "replace"), "html.parser")


def clean(text: str) -> str:
    text = htmllib.unescape(text).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out, blank = [], 0
    for ln in lines:
        if not ln:
            blank += 1
            if blank == 1:
                out.append("")
            continue
        blank = 0
        out.append(ln)
    return "\n".join(out).strip()


def block_text(el) -> str:
    for t in el.find_all(["script", "style", "button", "nav"]):
        t.decompose()
    for br in el.find_all("br"):
        br.replace_with("\n")
    for blk in el.find_all(["p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "dt", "dd", "div"]):
        blk.insert_before("\n")
    return clean(el.get_text(""))


# ---------------------------------------------------------------- 첨부 파싱
def hwpx_text(data: bytes) -> str:
    """HWPX = ZIP + XML. Contents/section*.xml 의 문단(<hp:p>)별 텍스트(<hp:t>)를 이어 붙인다."""
    paras = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n)):
            xml = z.read(name).decode("utf-8", "replace")
            for p in re.split(r"<hp:p[\s>]", xml)[1:]:
                t = "".join(re.findall(r"<hp:t(?:\s[^>]*)?>(.*?)</hp:t>", p, flags=re.S))
                t = re.sub(r"<[^>]+>", "", t)
                if t.strip():
                    paras.append(htmllib.unescape(t))
    return clean("\n".join(paras))


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return clean("\n".join((pg.extract_text() or "") for pg in reader.pages[:15]))


def attachment_texts(page: BeautifulSoup) -> list[tuple[str, str]]:
    out = []
    box = page.select_one(".attach-box") or page.select_one(".attach-file-box")
    if not box:
        return out
    seen = set()
    for a in box.find_all("a", href=True):
        href = a["href"]
        if "fileDown.do" not in href or href in seen:
            continue
        seen.add(href)
        name = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        ext = re.search(r"\.(hwpx|pdf|hwp)\b", name.lower())
        if not ext or ext.group(1) == "hwp":
            continue  # .hwp(구형 바이너리)는 건너뜀
        name = name[: ext.end()]
        low = name.lower()
        try:
            data = fetch(href).content
            FILE_CACHE.mkdir(parents=True, exist_ok=True)
            (FILE_CACHE / re.sub(r'[\\/:*?"<>|]', "_", name)[:120]).write_bytes(data)
            text = hwpx_text(data) if low.endswith(".hwpx") else pdf_text(data)
            if len(text) > 50:
                out.append((name, text))
        except Exception as e:  # noqa: BLE001
            print(f"      첨부 실패 {name[:40]}: {e}")
    return out


# ---------------------------------------------------------------- 게시판
def board_links(bbs: str, menu: str, pages: int) -> list[tuple[str, str]]:
    links, seen = [], set()
    for p in range(1, pages + 1):
        s = soup(f"/fss/bbs/{bbs}/list.do?menuNo={menu}&pageIndex={p}")
        new = 0
        for a in s.select("div.contents a[href]"):
            href = a["href"]
            m = re.search(r"nttId=(\d+)", href)
            if f"{bbs}/view.do" in href and m and m.group(1) not in seen:
                seen.add(m.group(1))
                links.append((re.sub(r"\s+", " ", a.get_text(" ", strip=True)),
                              f"/fss/bbs/{bbs}/view.do?nttId={m.group(1)}&menuNo={menu}"))
                new += 1
        print(f"   목록 {bbs} p{p}: {new}건")
        if new == 0:
            break
    return links


def read_post(path: str) -> dict:
    s = soup(path)
    title_el = s.select_one(".krds-bd-view .page-title-wrap") or s.select_one(".krds-bd-view h3") \
        or s.select_one(".krds-bd-view h2")
    info = s.select_one(".bd-info") or s.select_one(".sub-info")
    info_text = re.sub(r"\s+", " ", info.get_text(" ")) if info else ""
    date = re.search(r"등록일\s*(\d{4}-\d{2}-\d{2})", info_text)
    body = s.select_one(".n-dbdata")
    return {
        "title": re.sub(r"\s+", " ", title_el.get_text(" ", strip=True)) if title_el else "",
        "date": date.group(1) if date else "",
        "body": block_text(body) if body else "",
        "attachments": attachment_texts(s),
    }


# ---------------------------------------------------------------- 문서화
def chunk(text: str, size: int = 700, overlap: int = 100) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            chunks.append(cur)
            cur = cur[-overlap:]
        cur = (cur + "\n" + p).strip()
    if cur:
        chunks.append(cur)
    return [c for c in chunks if len(c) >= 80]


def scenarios_for(text: str) -> list[str]:
    hit = [k for k, pat in SCENARIO_KEYWORDS.items() if len(re.findall(pat, text)) >= 1]
    return hit or list(SCENARIO_KEYWORDS)


def to_docs(prefix: str, title: str, text: str, source: str, url: str, default_type: str) -> list[dict]:
    docs = []
    for i, ch in enumerate(chunk(text)):
        dtype = default_type
        if default_type == "case" and len(GUIDE_HINTS.findall(ch)) >= 3:
            dtype = "guide"
        docs.append({
            "id": f"{prefix}-{i}", "type": dtype, "scenario": scenarios_for(title + " " + ch),
            "title": title[:80] + (f" ({i + 1})" if i else ""), "text": ch, "source": source, "url": url,
        })
    return docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-pages", type=int, default=10)
    ap.add_argument("--alert-pages", type=int, default=15)
    ap.add_argument("--refilter", action="store_true", help="재수집 없이 기존 결과에 관련성 필터만 다시 적용")
    a = ap.parse_args()

    if a.refilter:
        docs = [json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines() if line.strip()]
        man = json.loads(MANIFEST.read_text(encoding="utf-8"))
        keep_titles = {m["title"] for m in man["items"] if m["kind"] == "page" or relevant(m["title"])}
        dropped = [m["title"] for m in man["items"] if m["title"] not in keep_titles]
        man["items"] = [m for m in man["items"] if m["title"] in keep_titles]
        docs = [d for d in docs if d["id"].startswith("fss-page") or relevant(re.sub(r"^\[[^\]]+\]\s*", "", d["title"]))]
        OUT.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs) + "\n", encoding="utf-8")
        MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"제외 {len(dropped)}건: {dropped}")
        print(f"남은 원문 {len(man['items'])}건 / 청크 {len(docs)}개")
        return

    docs: list[dict] = []
    manifest: list[dict] = []

    print("1) 정적 안내 페이지")
    for title, path, dtype in STATIC_PAGES:
        try:
            s = soup(path)
            main_el = s.select_one("div.contents .conts-area") or s.select_one("div.contents")
            text = block_text(main_el) if main_el else ""
            new = to_docs(f"fss-page-{re.search(r'menuNo=(\d+)', path).group(1)}", f"[금감원] {title}", text,
                          f"금융감독원 보이스피싱지킴이 · {title}", BASE + path, dtype)
            docs += new
            manifest.append({"kind": "page", "title": title, "url": BASE + path, "chars": len(text), "chunks": len(new)})
            print(f"   {title}: {len(text)}자 → {len(new)}청크")
        except Exception as e:  # noqa: BLE001
            print(f"   {title} 실패: {e}")

    print("2) 피해사례 게시판")
    for title, path in board_links("B0000059", "200359", a.case_pages):
        if not relevant(title):
            continue
        try:
            post = read_post(path)
            nid = re.search(r"nttId=(\d+)", path).group(1)
            text = post["body"] + "\n\n" + "\n\n".join(t for _, t in post["attachments"])
            ttl = post["title"] or title
            new = to_docs(f"fss-case-{nid}", f"[피해사례] {ttl}", text,
                          f"금융감독원 보이스피싱지킴이 · 피해사례 ({post['date']})", BASE + path, "case")
            docs += new
            manifest.append({"kind": "case", "title": ttl, "date": post["date"], "url": BASE + path,
                             "attachments": [n for n, _ in post["attachments"]], "chars": len(text), "chunks": len(new)})
            print(f"   {post['date']} {ttl[:50]} — 첨부 {len(post['attachments'])} / {len(new)}청크")
        except Exception as e:  # noqa: BLE001
            print(f"   실패 {title[:40]}: {e}")

    print("3) 소비자경보 (피싱 관련만)")
    for title, path in board_links("B0000175", "200204", a.alert_pages):
        if not ALERT_KEYWORDS.search(title) or not relevant(title):
            continue
        try:
            post = read_post(path)
            nid = re.search(r"nttId=(\d+)", path).group(1)
            text = post["body"] or "\n\n".join(t for _, t in post["attachments"])
            ttl = post["title"] or title
            new = to_docs(f"fss-alert-{nid}", f"[소비자경보] {ttl}", text,
                          f"금융감독원 소비자경보 ({post['date']})", BASE + path, "case")
            docs += new
            manifest.append({"kind": "alert", "title": ttl, "date": post["date"], "url": BASE + path,
                             "chars": len(text), "chunks": len(new)})
            print(f"   {post['date']} {ttl[:50]} — {len(new)}청크")
        except Exception as e:  # noqa: BLE001
            print(f"   실패 {title[:40]}: {e}")

    OUT.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs) + "\n", encoding="utf-8")
    MANIFEST.write_text(json.dumps({"collected_at": time.strftime("%Y-%m-%d %H:%M"), "items": manifest},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    by_type: dict[str, int] = {}
    for d in docs:
        by_type[d["type"]] = by_type.get(d["type"], 0) + 1
    print(f"\n완료: 원문 {len(manifest)}건 → 청크 {len(docs)}개 {by_type}")
    print(f"저장: {OUT}")


if __name__ == "__main__":
    main()
