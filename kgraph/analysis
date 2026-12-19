"""Text analysis: auto-tagging, unlinked-concept detection and note similarity."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from .parser import Note, norm_key
from .text import STOPWORDS, TOKEN_RE, content_stems, stem

_SEGMENT = re.compile(r"[.!?;:\n,()\[\]{}\"“”|/]+")
MAX_NGRAM = 3


# --------------------------------------------------------------------------- auto-tagging

def _runs(text: str):
    """Yield runs of consecutive content words (phrases never span stopwords/punctuation)."""
    for seg in _SEGMENT.split(text.lower()):
        run: list[str] = []
        for tok in TOKEN_RE.findall(seg):
            if tok in STOPWORDS or len(tok) < 3 or tok[0].isdigit():
                if run:
                    yield run
                run = []
            else:
                run.append(tok)
        if run:
            yield run


def phrase_counts(text: str):
    """Count 1..3-grams (keyed by stems) and remember the most common surface form."""
    counts: Counter = Counter()
    surfaces: dict[str, Counter] = defaultdict(Counter)
    for run in _runs(text):
        stems = [stem(t) for t in run]
        for n in range(1, MAX_NGRAM + 1):
            for i in range(len(run) - n + 1):
                key = " ".join(stems[i:i + n])
                counts[key] += 1
                surfaces[key][" ".join(run[i:i + n])] += 1
    return counts, surfaces


def _stem_string(text: str) -> str:
    return " ".join(stem(t) for t in TOKEN_RE.findall(text.lower()))


def _contains(a: str, b: str) -> bool:
    """Word-level containment of phrase b inside phrase a."""
    return f" {b} " in f" {a} "


def auto_tag(notes: list[Note], top_k: int = 6, max_vocab: int = 3) -> dict[str, list[dict]]:
    """Suggest tags per note.

    Two sources:
      * vocab   - an existing tag from elsewhere in the corpus that the text talks about
      * keyword - TF-IDF scored 1..3-word phrases, boosted when they occur in the
                  title, headings or bold text
    """
    n_docs = len(notes)
    per_doc = {}
    df: Counter = Counter()
    for n in notes:
        counts, surfaces = phrase_counts(n.plain)
        per_doc[n.id] = (counts, surfaces)
        df.update(counts.keys())

    vocab = Counter(t for n in notes for t in n.tags)
    result: dict[str, list[dict]] = {}

    for n in notes:
        counts, surfaces = per_doc[n.id]
        title_s = _stem_string(n.title)
        heads_s = " | ".join(_stem_string(h) for _, h in n.headings)
        bold_s = " | ".join(_stem_string(b) for b in n.bold)
        # padded once per note so membership tests inside the candidate loop are plain `in` checks
        title_p = f" {title_s} "
        heads_p = f" {heads_s.replace(' | ', '  ')} "
        bold_p = f" {bold_s.replace(' | ', '  ')} "
        have = {t.replace("-", " ") for t in n.tags}
        lower = n.plain.lower()

        picked: list[dict] = []
        # phrases that must not be repeated (or fragmented) by keyword tags
        taken: list[str] = [_stem_string(t) for t in have]

        # 1) vocabulary tags the text clearly discusses
        vocab_hits = []
        for tag in vocab:
            phrase = re.sub(r"[-_/]+", " ", tag)
            if phrase in have or tag in n.tags:
                continue
            hits = len(re.findall(r"\b" + re.escape(phrase) + r"s?\b", lower))
            if hits >= 2 or (hits >= 1 and re.search(r"\b" + re.escape(phrase) + r"s?\b", n.title.lower())):
                vocab_hits.append((hits, tag, phrase))
        for hits, tag, phrase in sorted(vocab_hits, reverse=True)[:max_vocab]:
            picked.append({"tag": tag, "score": round(5 + hits, 2), "source": "vocab"})
            taken.append(_stem_string(phrase))

        # 2) keyword phrases
        scored = []
        for key, tf in counts.items():
            words = key.count(" ") + 1
            padded = f" {key} "
            if padded in title_p:               # the note's own name (or a piece of it) says nothing new
                continue
            in_head = padded in heads_p
            in_bold = padded in bold_p
            d = df[key]
            if n_docs >= 8 and d / n_docs > 0.5:
                continue                        # appears everywhere: not discriminative
            # A tag should be a *recurring* idea: repeated here, emphasised by the author,
            # or shared with at least one other note. Hapax words are noise.
            if not (tf >= 2 or in_bold or in_head):
                continue
            boost = (1.4 if in_head else 1.0) * (1.6 if in_bold else 1.0)
            score = (1 + math.log(tf)) * math.log(1 + n_docs / d) * (1 + 0.4 * (words - 1)) * boost
            scored.append((score, key))
        scored.sort(key=lambda x: (-x[0], x[1]))

        chosen: list[tuple[float, str]] = []
        for score, key in scored:
            if len(picked) + len(chosen) >= top_k:
                break
            if any(_contains(c, key) or _contains(key, c) for c in taken + [k for _, k in chosen]):
                continue
            if key.replace(" ", "-") in n.tags or key in have:
                continue
            chosen.append((score, key))
        for score, key in chosen:
            surface = surfaces[key].most_common(1)[0][0]
            picked.append({"tag": surface.replace(" ", "-"), "score": round(score, 2), "source": "keyword"})
        result[n.id] = picked
    return result


# --------------------------------------------------------------------------- concept mentions

_WORD = re.compile(r"[A-Za-z0-9]+")
_GAP = re.compile(r"^[\s\-_'\u2019]+$")
_PLURALS = ("", "s", "es")


def _is_acronym(s: str) -> bool:
    return len(s) <= 6 and s == s.upper() and any(c.isalpha() for c in s)


def find_mentions(notes: list[Note], linked: dict[str, set[str]]) -> dict[str, list[dict]]:
    """Find plain-text mentions of other notes' titles/aliases that are not wiki-linked.

    Surfaces are indexed by their first word, so scanning a document costs O(tokens) instead of
    O(tokens x notes). Matching is case-insensitive, tolerant of hyphen/space variants and of a
    plural last word; short all-caps surfaces (ANN, LTP) must match case-exactly.
    """
    owners: dict[str, set[str]] = defaultdict(set)      # surface (normalised) -> note ids
    original: dict[str, str] = {}
    for n in notes:
        cands = {n.title, *n.aliases, re.sub(r"[-_]+", " ", n.path.rsplit("/", 1)[-1].rsplit(".", 1)[0])}
        for c in cands:
            k = norm_key(c)
            if len(k) < 3 or k in STOPWORDS:
                continue
            owners[k].add(n.id)
            original.setdefault(k, c)
    # ambiguous surfaces (shared by several notes) cannot be resolved automatically
    unique = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}
    if not unique:
        return {}

    by_first: dict[str, list[tuple[tuple[str, ...], str]]] = defaultdict(list)
    for k in unique:
        words = tuple(w.lower() for w in _WORD.findall(original[k]))
        if words:
            by_first[words[0]].append((words, k))
    for lst in by_first.values():
        lst.sort(key=lambda c: -len(c[0]))              # prefer the longest surface at a position

    out: dict[str, list[dict]] = {}
    for n in notes:
        text = n.plain_nolinks
        toks = [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(text)]
        low = [t[0].lower() for t in toks]
        found: dict[str, dict] = {}
        i = 0
        while i < len(low):
            w = low[i]
            hit = None
            for first in {w, w[:-1] if w.endswith("s") else w, w[:-2] if w.endswith("es") else w}:
                for words, key in by_first.get(first, ()):
                    ln = len(words)
                    if i + ln > len(low):
                        continue
                    if ln == 1:
                        ok = w in (words[0] + p for p in _PLURALS)
                    else:
                        ok = w == words[0] and all(low[i + j] == words[j] for j in range(1, ln - 1)) \
                            and low[i + ln - 1] in (words[-1] + p for p in _PLURALS) \
                            and all(_GAP.match(text[toks[i + j - 1][2]:toks[i + j][1]]) for j in range(1, ln))
                    if ok:
                        hit = (ln, key)
                        break
                if hit:
                    break
            if not hit:
                i += 1
                continue
            ln, key = hit
            a_pos, b_pos = toks[i][1], toks[i + ln - 1][2]
            matched = text[a_pos:b_pos]
            target = unique[key]
            surf = original[key]
            i += ln
            if target == n.id or target in linked.get(n.id, set()):
                continue
            if _is_acronym(surf) and matched.rstrip("s") != surf:
                continue                                 # "ANN" must be upper-case, not the name "Ann"
            rec = found.get(target)
            if rec is None:
                a, b = max(0, a_pos - 70), min(len(text), b_pos + 70)
                snippet = re.sub(r"\s+", " ", text[a:b]).strip()
                found[target] = {"target": target, "surface": matched, "count": 1,
                                 "snippet": ("\u2026" if a else "") + snippet + ("\u2026" if b < len(text) else "")}
            else:
                rec["count"] += 1
        if found:
            out[n.id] = sorted(found.values(), key=lambda r: (-r["count"], r["target"]))
    return out


# --------------------------------------------------------------------------- similarity

SIM_KEEP_TERMS = 60      # large corpora: compare only each note's strongest terms (approximate cosine)
SIM_TRUNCATE_AT = 150    # ...once there are more notes than this


def similarities(notes: list[Note], per_note: int = 5, min_sim: float = 0.06) -> dict[str, list[tuple[str, float]]]:
    """Cosine similarity over sublinear TF-IDF vectors (inverted-index accelerated).

    Exact for small corpora; above SIM_TRUNCATE_AT notes each vector is cut to its SIM_KEEP_TERMS
    heaviest terms, which keeps the build roughly linear while preserving the nearest neighbours."""
    n_docs = len(notes)
    tfs: dict[str, Counter] = {}
    df: Counter = Counter()
    for n in notes:
        c = Counter(content_stems(n.title + " " + n.title + " " + n.plain))
        tfs[n.id] = c
        df.update(c.keys())

    vecs: dict[str, dict[str, float]] = {}
    postings: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for nid, c in tfs.items():
        v = {t: (1 + math.log(f)) * math.log((n_docs + 1) / df[t]) for t, f in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        v = {t: x / norm for t, x in v.items() if x > 0}
        if n_docs > SIM_TRUNCATE_AT and len(v) > SIM_KEEP_TERMS:
            v = dict(sorted(v.items(), key=lambda kv: -kv[1])[:SIM_KEEP_TERMS])
        vecs[nid] = v
        for t, x in v.items():
            postings[t].append((nid, x))

    out: dict[str, list[tuple[str, float]]] = {}
    for nid, v in vecs.items():
        scores: dict[str, float] = defaultdict(float)
        for t, x in v.items():
            for other, y in postings[t]:
                if other != nid:
                    scores[other] += x * y
        top = sorted(((o, s) for o, s in scores.items() if s >= min_sim), key=lambda p: (-p[1], p[0]))
        out[nid] = [(o, round(s, 4)) for o, s in top[:per_note]]
    return out
