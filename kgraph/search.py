"""Small BM25F-style full-text index with tag:/folder: operators, "phrases" and prefix typeahead."""
from __future__ import annotations

import bisect
import math
import re
from collections import Counter

from .text import STOPWORDS, stem, tokens

FIELD_WEIGHTS = {"title": 4.0, "aliases": 3.0, "tags": 3.0, "headings": 2.0, "body": 1.0}
K1, B = 1.4, 0.75


def _index_terms(text: str) -> list[str]:
    return [stem(t) for t in tokens(text) if t not in STOPWORDS]


class SearchIndex:
    def __init__(self, docs: list[dict]):
        """docs: dicts with id,title,aliases,tags(all),headings,plain,folder."""
        self.docs = {d["id"]: d for d in docs}
        self.tf: dict[str, Counter] = {}
        self.dl: dict[str, float] = {}
        self.df: Counter = Counter()
        self.lower: dict[str, str] = {}
        self.tagset: dict[str, set[str]] = {}
        for d in docs:
            c: Counter = Counter()
            for field, text in (
                ("title", d["title"]),
                ("aliases", " ".join(d["aliases"])),
                ("tags", " ".join(t.replace("-", " ") for t in d["tags"])),
                ("headings", " ".join(d["headings"])),
                ("body", d["plain"]),
            ):
                w = FIELD_WEIGHTS[field]
                for term in _index_terms(text):
                    c[term] += w
            self.tf[d["id"]] = c
            self.dl[d["id"]] = sum(c.values())
            self.df.update(c.keys())
            self.lower[d["id"]] = d["plain"].lower()
            self.tagset[d["id"]] = set(d["tags"])
        self.n = max(len(docs), 1)
        self.avgdl = (sum(self.dl.values()) / self.n) or 1.0
        self.vocab = sorted(self.df)

    # ------------------------------------------------------------------ query parsing
    @staticmethod
    def parse(q: str) -> dict:
        phrases = [p.strip().lower() for p in re.findall(r'"([^"]+)"', q) if p.strip()]
        rest = re.sub(r'"[^"]*"', " ", q)
        tags = [t.lower().lstrip("#") for t in re.findall(r"\btag:(\S+)", rest)]
        folders = [f.lower().rstrip("/") for f in re.findall(r"\bfolder:(\S+)", rest)]
        rest = re.sub(r"\b(?:tag|folder):\S+", " ", rest)
        words = [w for w in tokens(rest) if w not in STOPWORDS]
        prefix = None
        m = re.search(r"([A-Za-z0-9]+)$", q)
        if m and len(m.group(1)) >= 2 and words and words[-1] == m.group(1).lower():
            prefix = m.group(1).lower()
        return {"words": words, "phrases": phrases, "tags": tags, "folders": folders, "prefix": prefix}

    def _prefix_terms(self, prefix: str, cap: int = 24) -> list[str]:
        i = bisect.bisect_left(self.vocab, prefix)
        out = []
        while i < len(self.vocab) and self.vocab[i].startswith(prefix) and len(out) < cap:
            out.append(self.vocab[i])
            i += 1
        return out

    # ------------------------------------------------------------------ scoring
    def _bm25(self, nid: str, term: str, weight: float) -> float:
        f = self.tf[nid].get(term, 0.0)
        if not f:
            return 0.0
        d = self.df[term]
        idf = math.log(1 + (self.n - d + 0.5) / (d + 0.5))
        return weight * idf * f * (K1 + 1) / (f + K1 * (1 - B + B * self.dl[nid] / self.avgdl))

    def search(self, q: str, limit: int = 25) -> dict:
        p = self.parse(q)
        qterms: list[tuple[str, float]] = []
        for w in p["words"]:
            if w == p["prefix"]:
                continue
            qterms.append((stem(w), 1.0))
        if p["prefix"]:
            qterms.append((stem(p["prefix"]), 1.0))
            for t in self._prefix_terms(p["prefix"]):
                qterms.append((t, 0.6))

        candidates = list(self.docs)
        if p["tags"]:
            candidates = [i for i in candidates if all(t in self.tagset[i] for t in p["tags"])]
        if p["folders"]:
            candidates = [i for i in candidates
                          if all(self.docs[i]["folder"].lower().startswith(f) for f in p["folders"])]
        for ph in p["phrases"]:
            candidates = [i for i in candidates if ph in self.lower[i] or ph in self.docs[i]["title"].lower()]

        have_text = bool(qterms or p["phrases"])
        scored = []
        for nid in candidates:
            s = 0.0
            for term, w in qterms:
                s += self._bm25(nid, term, w)
            for ph in p["phrases"]:
                s += 3.0 * (1 + self.lower[nid].count(ph) * 0.2)
            if have_text and s <= 0:
                continue
            scored.append((s, nid))
        scored.sort(key=lambda x: (-x[0], self.docs[x[1]]["title"].lower()))

        highlight = list(dict.fromkeys(p["words"] + p["phrases"]))
        rx = self._highlight_regex(highlight)
        results = []
        for s, nid in scored[:limit]:
            d = self.docs[nid]
            results.append({
                "id": nid, "title": d["title"], "folder": d["folder"], "score": round(s, 3),
                "tags": d["tags"][:6], "snippet": self._snippet(d["plain"], rx),
            })
        return {"query": q, "highlight": highlight, "total": len(scored), "results": results}

    @staticmethod
    def _highlight_regex(words: list[str]):
        pats = []
        for w in words:
            pats.append(r"\b" + re.escape(w) + r"\w*")
            s = stem(w)
            if s != w:
                pats.append(r"\b" + re.escape(s) + r"\w*")
        return re.compile("|".join(dict.fromkeys(pats)), re.I) if pats else None

    @staticmethod
    def _snippet(text: str, rx, width: int = 180) -> str:
        flat = re.sub(r"\s+", " ", text).strip()
        if not rx:
            return flat[:width] + ("…" if len(flat) > width else "")
        pos = [m.start() for m in rx.finditer(flat)]
        if not pos:
            return flat[:width] + ("…" if len(flat) > width else "")
        best, best_n = pos[0], 0
        for i, p0 in enumerate(pos):
            n = sum(1 for p1 in pos[i:] if p1 - p0 <= width)
            if n > best_n:
                best, best_n = p0, n
        start = max(0, best - 40)
        if start:
            sp = flat.find(" ", start)
            start = sp + 1 if 0 <= sp < best else start
        end = min(len(flat), start + width)
        return ("…" if start else "") + flat[start:end].strip() + ("…" if end < len(flat) else "")
