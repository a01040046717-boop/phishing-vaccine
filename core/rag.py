"""하이브리드 RAG 검색기.

- 문서: data/knowledge/*.jsonl  (+ data/knowledge/raw/*.txt|*.md 를 자동 청크 분할)
- Dense: Gemini 임베딩 (문서 임베딩은 data/cache 에 해시 키로 캐시 → API 호출 최소화)
- Sparse: 한국어 문자 bigram BM25 (형태소 분석기 없이도 견고, 임베딩 실패 시 단독 사용)
- 최종 점수 = 0.7 * dense + 0.3 * sparse (각각 0~1 정규화), type/scenario 메타데이터 필터
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from core import config, llm


@dataclass
class Doc:
    id: str
    type: str                 # script | case | guide
    scenario: list[str]
    title: str
    text: str
    source: str
    meta: dict = field(default_factory=dict)

    @property
    def content(self) -> str:
        return f"{self.title}\n{self.text}"


# ---------------------------------------------------------------- 로딩
def _chunk(text: str, size: int = 500, overlap: int = 80) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            chunks.append(cur)
            cur = cur[-overlap:]
        cur = (cur + "\n" + p).strip()
    if cur:
        chunks.append(cur)
    return chunks


def load_docs() -> list[Doc]:
    docs: list[Doc] = []
    for path in sorted(config.KNOWLEDGE_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                docs.append(Doc(d["id"], d["type"], d["scenario"], d["title"], d["text"], d.get("source", ""),
                                {k: v for k, v in d.items() if k not in Doc.__dataclass_fields__}))
    raw_dir = config.KNOWLEDGE_DIR / "raw"
    if raw_dir.exists():
        # 파일 첫 줄에 메타데이터를 둘 수 있다:  # type=script scenario=family,agency source=금융감독원 그놈목소리
        for path in sorted([*raw_dir.glob("*.txt"), *raw_dir.glob("*.md")]):
            text = path.read_text(encoding="utf-8")
            meta = {"type": "case", "scenario": "family,delivery,agency,loan", "source": path.name}
            first = text.splitlines()[0] if text else ""
            if first.startswith("#") and "=" in first:
                for kv in re.findall(r"(\w+)=([^\s]+)", first):
                    meta[kv[0]] = kv[1].replace("_", " ")
                text = "\n".join(text.splitlines()[1:])
            for i, ch in enumerate(_chunk(text)):
                docs.append(Doc(f"raw-{path.stem}-{i}", meta["type"], meta["scenario"].split(","),
                                f"{path.stem} ({i + 1})", ch, meta["source"]))
    return docs


# ---------------------------------------------------------------- Sparse (BM25)
def _tokens(text: str) -> list[str]:
    text = re.sub(r"[^0-9a-zA-Z가-힣]+", " ", text.lower())
    toks = []
    for w in text.split():
        toks.append(w)
        toks.extend(w[i : i + 2] for i in range(len(w) - 1))  # 문자 bigram
    return toks


class BM25:
    def __init__(self, corpus: list[str], k1: float = 1.5, b: float = 0.75):
        self.docs = [Counter(_tokens(t)) for t in corpus]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lens) / max(len(self.lens), 1)
        df = Counter(tok for d in self.docs for tok in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> np.ndarray:
        q = _tokens(query)
        out = np.zeros(len(self.docs))
        for i, (d, L) in enumerate(zip(self.docs, self.lens)):
            s = 0.0
            for t in q:
                if t in d:
                    tf = d[t]
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * L / self.avg))
            out[i] = s
        return out


# ---------------------------------------------------------------- Retriever
def _norm(x: np.ndarray) -> np.ndarray:
    if x.size == 0 or x.max() - x.min() < 1e-9:
        return np.zeros_like(x)
    return (x - x.min()) / (x.max() - x.min())


class Retriever:
    def __init__(self, use_dense: bool = True):
        self.docs = load_docs()
        self.bm25 = BM25([d.content for d in self.docs])
        self.emb: np.ndarray | None = None
        self.dense_error = ""
        if use_dense:
            try:
                self.emb = self._doc_embeddings()
            except Exception as e:  # noqa: BLE001 — 임베딩 실패 시 BM25만으로 동작
                self.dense_error = str(e)[:120]

    def _doc_embeddings(self) -> np.ndarray:
        cache_path = config.CACHE_DIR / f"emb_{config.EMBED_MODEL}_{config.EMBED_DIM}.json"
        cache: dict[str, list[float]] = {}
        if cache_path.exists():
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        keys = [hashlib.sha1(d.content.encode()).hexdigest() for d in self.docs]
        missing = [(k, d.content) for k, d in zip(keys, self.docs) if k not in cache]
        # 무료 한도(분당 요청 수)를 넘지 않도록 작은 묶음으로 나눠 임베딩하고, 묶음마다 캐시에 저장
        batch = 20
        for i in range(0, len(missing), batch):
            part = missing[i : i + batch]
            for attempt in range(4):
                try:
                    vecs = llm.embed([c for _, c in part], "RETRIEVAL_DOCUMENT")
                    break
                except Exception as e:  # noqa: BLE001
                    if "429" not in str(e) or attempt == 3:
                        raise
                    time.sleep(62)  # 분당 한도 → 1분 대기 후 재시도
            cache.update({k: v for (k, _), v in zip(part, vecs)})
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            if i + batch < len(missing):
                time.sleep(2)
        m = np.array([cache[k] for k in keys], dtype=np.float32)
        return m / np.linalg.norm(m, axis=1, keepdims=True)

    @property
    def mode(self) -> str:
        return "hybrid(dense+BM25)" if self.emb is not None else "BM25"

    def search(
        self, query: str, k: int = 4, types: tuple[str, ...] | None = None, scenario: str | None = None,
        origin: str | None = None,
    ) -> list[tuple[Doc, float]]:
        """origin: 'fss'(금감원 수집 원문 전체) | 'fss-page'(금감원 공식 안내 페이지) | 'seed'(자체 구성) | None"""
        def ok_origin(d: Doc) -> bool:
            if origin is None:
                return True
            if origin == "seed":
                return origin_of(d) == "seed"
            return d.id.startswith(origin + "-")

        mask = np.array([
            (types is None or d.type in types) and (scenario is None or scenario in d.scenario) and ok_origin(d)
            for d in self.docs
        ])
        if not mask.any():
            return []
        sparse = _norm(self.bm25.scores(query))
        score = sparse
        if self.emb is not None:
            try:
                q = np.array(llm.embed([query], "RETRIEVAL_QUERY")[0], dtype=np.float32)
                dense = _norm(self.emb @ (q / np.linalg.norm(q)))
                score = 0.7 * dense + 0.3 * sparse
            except Exception:  # noqa: BLE001
                pass
        score = np.where(mask, score, -1)
        idx = np.argsort(-score)[:k]
        return [(self.docs[i], float(score[i])) for i in idx if score[i] >= 0]


    def search_mixed(
        self, query: str, plan: list[tuple[tuple[str, ...], str | None, int]], scenario: str | None = None
    ) -> list[tuple[Doc, float]]:
        """출처·유형별 할당량대로 검색해 합친다. plan = [(types, origin, k), ...]
        짧고 질의에 맞춰 쓴 자체 구성 문서가 실제 원문을 밀어내지 않도록 출처를 섞기 위함."""
        out: list[tuple[Doc, float]] = []
        seen: set[str] = set()
        for types, origin, k in plan:
            hits = self.search(query, k=k + 2, types=types, scenario=scenario, origin=origin)
            if not hits and scenario:  # 해당 시나리오 태그 문서가 없으면 전체에서
                hits = self.search(query, k=k + 2, types=types, origin=origin)
            added = 0
            for d, s in hits:
                if d.id not in seen and added < k:
                    out.append((d, s))
                    seen.add(d.id)
                    added += 1
        return out


def origin_of(d: Doc) -> str:
    return "fss" if d.id.startswith("fss-") else "seed"


_retriever: Retriever | None = None


def get_retriever() -> Retriever:
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def format_docs(hits: list[tuple[Doc, float]], max_chars: int = 600) -> str:
    return "\n\n".join(f"[{d.id}] {d.title}\n{d.text[:max_chars]}\n(출처: {d.source})" for d, _ in hits)
