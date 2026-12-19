"""Markdown parsing: front-matter, headings, wiki/markdown links and #tags."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

FRONT_RE = re.compile(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
FENCE_RE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.S | re.M)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
WIKI_RE = re.compile(r"\[\[([^\]|#]+)(?:#([^\]|]+))?(?:\|([^\]]+))?\]\]")
MDLINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
TAG_RE = re.compile(r"(?:^|(?<=[\s(]))#([A-Za-z][\w\-/]*)", re.M)
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__")
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")

SKIP_DIRS = {"node_modules", "__pycache__", "venv", ".venv", "dist", "build"}
EXTENSIONS = (".md", ".markdown")


@dataclass
class Link:
    raw: str          # target text exactly as written (wiki target or relative path)
    text: str         # display text
    kind: str         # "wiki" | "md"
    anchor: str = ""


@dataclass
class Note:
    id: str
    path: str                     # posix path relative to the notes root
    folder: str
    title: str
    aliases: list[str]
    tags: list[str]               # explicit tags (front-matter + inline)
    meta: dict
    body: str
    headings: list[tuple[int, str]]
    bold: list[str]
    links: list[Link]
    words: int
    mtime: float
    size: int
    plain: str = ""               # prose with link text kept
    plain_nolinks: str = ""       # prose with links blanked (for mention detection)


# --------------------------------------------------------------------------- helpers

def norm_key(s: str) -> str:
    """Normalisation used for matching titles / aliases / link targets."""
    return re.sub(r"[\s_\-]+", " ", s.strip().lower())


def norm_tag(t: str) -> str:
    t = t.strip().lstrip("#").lower()
    t = re.sub(r"\s+", "-", t)
    return t.strip("-_.,;:")


def strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub(" ", FENCE_RE.sub(" ", text))


def blank_links(text: str) -> str:
    return MDLINK_RE.sub(" ", WIKI_RE.sub(" ", text))


def to_plain(text: str, keep_links: bool = True) -> str:
    """Reduce markdown to prose. Code is dropped; link text is kept or blanked."""
    t = strip_code(text)
    t = IMAGE_RE.sub(" ", t)
    if keep_links:
        t = WIKI_RE.sub(lambda m: m.group(3) or m.group(1), t)
        t = MDLINK_RE.sub(lambda m: m.group(1), t)
    else:
        t = blank_links(t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = TAG_RE.sub(lambda m: m.group(1).replace("-", " ").replace("_", " "), t)
    t = re.sub(r"^[ \t]*(?:#{1,6}|>+|[-*+]|\d+[.)])[ \t]+", "", t, flags=re.M)
    t = re.sub(r"\*{1,3}|~~|(?<!\w)_+|_+(?!\w)", "", t)
    t = t.replace("|", " ")
    return re.sub(r"[ \t]+", " ", t).strip()


# --------------------------------------------------------------------------- front-matter

def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    return v


def _scalar(v: str):
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_unquote(x) for x in inner.split(",") if x.strip()] if inner else []
    return _unquote(v)


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse a small YAML subset: `key: value`, `key: [a, b]`, and `- item` lists."""
    m = FRONT_RE.match(text)
    if not m:
        return {}, text
    meta: dict = {}
    key = None
    for raw in m.group(1).splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        kv = re.match(r"^([A-Za-z_][\w\-]*)\s*:\s*(.*)$", raw)
        if kv and not raw.startswith((" ", "\t")):
            key = kv.group(1).lower()
            val = kv.group(2).strip()
            meta[key] = _scalar(val) if val else []
        elif key is not None and raw.strip().startswith("- "):
            if not isinstance(meta[key], list):
                meta[key] = [meta[key]]
            meta[key].append(_unquote(raw.strip()[2:]))
    return meta, text[m.end():]


def _as_list(v, split_ws: bool = False) -> list[str]:
    if v is None:
        return []
    if isinstance(v, list):
        items = [str(x) for x in v]
    else:
        items = re.split(r"[,\s]+" if split_ws else r",", str(v))
    return [i.strip() for i in items if i and i.strip()]


# --------------------------------------------------------------------------- note parsing

def parse_text(path: str, raw: str, mtime: float = 0.0, size: int = 0, note_id: str | None = None) -> Note:
    meta, body = parse_frontmatter(raw)
    clean = strip_code(body)

    headings = [(len(m.group(1)), re.sub(r"[*_`]", "", m.group(2)).strip())
                for m in HEADING_RE.finditer(clean)]
    stem_name = Path(path).stem
    title = str(meta.get("title") or "").strip()
    if not title:
        h1 = next((h for lvl, h in headings if lvl == 1), "")
        title = h1 or re.sub(r"[-_]+", " ", stem_name).strip()

    aliases = _as_list(meta.get("aliases", meta.get("alias")))
    aliases = [a for a in dict.fromkeys(aliases) if a.lower() != title.lower()]

    bold = [(m.group(1) or m.group(2)).strip() for m in BOLD_RE.finditer(clean)]

    links: list[Link] = []
    for m in WIKI_RE.finditer(clean):
        target = m.group(1).strip()
        if target:
            links.append(Link(target, (m.group(3) or target).strip(), "wiki", (m.group(2) or "").strip()))
    for m in MDLINK_RE.finditer(WIKI_RE.sub(" ", clean)):
        url = m.group(2)
        if url.startswith("#") or SCHEME_RE.match(url):
            continue
        base, _, anchor = url.partition("#")
        base = base.split("?")[0]
        if base.lower().endswith(EXTENSIONS):
            links.append(Link(base, m.group(1).strip(), "md", anchor))

    tags: list[str] = []
    for t in _as_list(meta.get("tags", meta.get("tag")), split_ws=True):
        tags.append(norm_tag(t))
    for m in TAG_RE.finditer(blank_links(clean)):
        tags.append(norm_tag(m.group(1)))
    tags = [t for t in dict.fromkeys(tags) if t]

    plain = to_plain(body, keep_links=True)
    folder = str(Path(path).parent.as_posix())
    return Note(
        id=note_id or slugify(path),
        path=path,
        folder="" if folder == "." else folder,
        title=title,
        aliases=aliases,
        tags=tags,
        meta=meta,
        body=body,
        headings=headings,
        bold=bold,
        links=links,
        words=len(re.findall(r"\w+", plain)),
        mtime=mtime,
        size=size,
        plain=plain,
        plain_nolinks=to_plain(body, keep_links=False),
    )


def slugify(path: str) -> str:
    p = re.sub(r"\.(md|markdown)$", "", path, flags=re.I)
    return re.sub(r"[^a-z0-9/_\-]+", "-", p.lower()).strip("-") or "note"


def iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if fn.lower().endswith(EXTENSIONS) and not fn.startswith("."):
                yield Path(dirpath) / fn


def scan_signature(root: Path) -> tuple:
    sig = []
    for f in iter_files(root):
        try:
            st = f.stat()
        except OSError:
            continue
        sig.append((f.relative_to(root).as_posix(), st.st_mtime_ns, st.st_size))
    return tuple(sig)


def scan_notes(root: Path) -> list[Note]:
    notes: list[Note] = []
    used: set[str] = set()
    for f in iter_files(root):
        try:
            raw = f.read_text(encoding="utf-8", errors="replace")
            st = f.stat()
        except OSError:
            continue
        rel = f.relative_to(root).as_posix()
        nid = base = slugify(rel)
        i = 2
        while nid in used:
            nid = f"{base}-{i}"
            i += 1
        used.add(nid)
        notes.append(parse_text(rel, raw, st.st_mtime, st.st_size, nid))
    return notes
