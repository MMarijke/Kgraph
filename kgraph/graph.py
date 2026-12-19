"""Knowledge graph assembly: link resolution, edges, communities, details, search."""
from __future__ import annotations

import posixpath
import re
import threading
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

from .analysis import auto_tag, find_mentions, similarities
from .parser import Note, norm_key, scan_notes, scan_signature
from .search import SearchIndex

GHOST = "ghost:"
SIM_EDGE_MIN = 0.05       # similarity edges below this are not even sent to the client
SIM_PER_NOTE = 4          # each note keeps its top-N most similar partners as edges


def local_moving_communities(nodes: list[str], adj: dict[str, dict[str, float]], max_passes: int = 25) -> dict[str, int]:
    """Louvain phase-1 (greedy modularity optimisation by local moving). Deterministic."""
    m2 = sum(w for n in nodes for w in adj[n].values())
    comm = {n: i for i, n in enumerate(nodes)}
    if m2 == 0:
        return comm
    k = {n: sum(adj[n].values()) for n in nodes}
    tot = {comm[n]: k[n] for n in nodes}
    for _ in range(max_passes):
        moved = False
        for n in nodes:
            old = comm[n]
            to_comm: dict[int, float] = defaultdict(float)
            for nb, w in adj[n].items():
                if nb != n:
                    to_comm[comm[nb]] += w
            tot[old] -= k[n]
            best, best_gain = old, to_comm.get(old, 0.0) - tot[old] * k[n] / m2
            for c, w in sorted(to_comm.items()):
                gain = w - tot[c] * k[n] / m2
                if gain > best_gain + 1e-12:
                    best, best_gain = c, gain
            tot[best] = tot.get(best, 0.0) + k[n]
            if best != old:
                comm[n] = best
                moved = True
        if not moved:
            break
    return comm


class KnowledgeGraph:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"notes directory not found: {self.root}")
        self._lock = threading.RLock()
        self._sig: tuple | None = None
        self.refresh(force=True)

    # ------------------------------------------------------------------ lifecycle
    def refresh(self, force: bool = False) -> bool:
        """Rebuild if any markdown file changed on disk. Returns True when rebuilt."""
        with self._lock:
            sig = scan_signature(self.root)
            if not force and sig == self._sig:
                return False
            self._build()
            self._sig = sig
            return True

    # ------------------------------------------------------------------ link resolution
    def _make_resolver(self, notes: list[Note]):
        by_key: dict[str, str] = {}
        by_path: dict[str, str] = {}
        for n in notes:
            by_key.setdefault(norm_key(n.title), n.id)
        for n in notes:
            for a in n.aliases:
                by_key.setdefault(norm_key(a), n.id)
        for n in notes:
            stem_name = n.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            by_key.setdefault(norm_key(stem_name), n.id)
            noext = re.sub(r"\.(md|markdown)$", "", n.path, flags=re.I).lower()
            by_path[noext] = n.id
            by_key.setdefault(norm_key(noext), n.id)

        def resolve(note: Note, link) -> str | None:
            if link.kind == "wiki":
                for cand in (link.raw, link.raw.rsplit("/", 1)[-1]):
                    hit = by_key.get(norm_key(cand))
                    if hit:
                        return hit
                return None
            target = unquote(link.raw)
            base = posixpath.dirname(note.path)
            joined = posixpath.normpath(posixpath.join(base, target)) if not target.startswith("/") else target.lstrip("/")
            noext = re.sub(r"\.(md|markdown)$", "", joined, flags=re.I).lower()
            return by_path.get(noext) or by_key.get(norm_key(posixpath.basename(noext)))

        return resolve

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        notes = scan_notes(self.root)
        self.notes: dict[str, Note] = {n.id: n for n in notes}
        resolve = self._make_resolver(notes)

        # explicit links ------------------------------------------------------------
        self.link_items: dict[str, list[dict]] = {}
        out_targets: dict[str, set[str]] = defaultdict(set)
        ghosts: dict[str, dict] = {}
        for n in notes:
            items = []
            for ln in n.links:
                tid = resolve(n, ln)
                exists = tid is not None
                if not exists:
                    tid = GHOST + norm_key(ln.raw).replace(" ", "-")
                    g = ghosts.setdefault(tid, {"title": ln.raw, "from": set()})
                    g["from"].add(n.id)
                items.append({"raw": ln.raw, "text": ln.text, "kind": ln.kind, "target": tid, "exists": exists})
                if tid != n.id:
                    out_targets[n.id].add(tid)
            self.link_items[n.id] = items

        # analysis ------------------------------------------------------------------
        self.auto = auto_tag(notes)
        self.mentions = find_mentions(notes, out_targets)
        self.sim = similarities(notes)

        mentioned_by: dict[str, list[dict]] = defaultdict(list)
        for src, ms in self.mentions.items():
            for m in ms:
                mentioned_by[m["target"]].append({"id": src, "surface": m["surface"], "count": m["count"],
                                                  "snippet": m["snippet"]})
        self.mentioned_by = dict(mentioned_by)

        # edges ---------------------------------------------------------------------
        edges: list[dict] = []
        used: set[frozenset] = set()
        seen_dir: set[tuple[str, str]] = set()
        for src in sorted(out_targets):
            for tgt in sorted(out_targets[src]):
                if (src, tgt) in seen_dir:
                    continue
                mutual = tgt in out_targets and src in out_targets[tgt]
                seen_dir.add((src, tgt))
                if mutual:
                    seen_dir.add((tgt, src))
                edges.append({"source": src, "target": tgt, "type": "link", "weight": 1.0,
                              "mutual": mutual, "dangling": tgt.startswith(GHOST)})
                used.add(frozenset((src, tgt)))

        mention_pairs: dict[frozenset, dict] = {}
        for src in sorted(self.mentions):
            for m in self.mentions[src]:
                pair = frozenset((src, m["target"]))
                if pair in used:
                    continue
                e = mention_pairs.get(pair)
                if e:
                    e["mutual"] = True
                    e["weight"] += m["count"]
                else:
                    mention_pairs[pair] = {"source": src, "target": m["target"], "type": "mention",
                                           "weight": float(m["count"]), "mutual": False, "dangling": False}
        for pair, e in mention_pairs.items():
            used.add(pair)
            edges.append(e)

        sim_pairs: dict[frozenset, float] = {}
        for src, lst in self.sim.items():
            for other, w in lst[:SIM_PER_NOTE]:
                if w < SIM_EDGE_MIN:
                    continue
                pair = frozenset((src, other))
                if pair in used:
                    continue
                if w > sim_pairs.get(pair, 0):
                    sim_pairs[pair] = w
        for pair, w in sorted(sim_pairs.items(), key=lambda kv: sorted(kv[0])):
            a, b = sorted(pair)
            edges.append({"source": a, "target": b, "type": "similar", "weight": round(w, 3),
                          "mutual": True, "dangling": False})

        # nodes ---------------------------------------------------------------------
        nodes: list[dict] = []
        for n in notes:
            nodes.append({
                "id": n.id, "title": n.title, "kind": "note", "folder": n.folder, "path": n.path,
                "tags": n.tags, "autoTags": [a["tag"] for a in self.auto[n.id]],
                "aliases": n.aliases, "words": n.words,
                "snippet": (n.plain[:170] + ("…" if len(n.plain) > 170 else "")),
            })
        for gid, g in sorted(ghosts.items()):
            nodes.append({"id": gid, "title": g["title"], "kind": "ghost", "folder": "", "path": "",
                          "tags": [], "autoTags": [], "aliases": [], "words": 0,
                          "snippet": "Unresolved link — no note with this name exists yet."})

        # communities ---------------------------------------------------------------
        ids = [n["id"] for n in nodes]
        adj: dict[str, dict[str, float]] = {i: {} for i in ids}
        for e in edges:
            w = {"link": 1.0, "mention": 0.5}.get(e["type"]) or 1.5 * e["weight"]
            adj[e["source"]][e["target"]] = adj[e["source"]].get(e["target"], 0) + w
            adj[e["target"]][e["source"]] = adj[e["target"]].get(e["source"], 0) + w
        raw_comm = local_moving_communities(ids, adj)
        sizes = Counter(raw_comm.values())
        order = {c: i for i, (c, _) in enumerate(sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0])))}
        degree = Counter()
        for e in edges:
            if e["type"] != "similar":
                degree[e["source"]] += 1
                degree[e["target"]] += 1
        comm_members: dict[int, list[dict]] = defaultdict(list)
        for nd in nodes:
            nd["community"] = order[raw_comm[nd["id"]]]
            nd["degree"] = degree[nd["id"]]
            comm_members[nd["community"]].append(nd)
        communities = []
        used_names: set[str] = set()
        for cid in sorted(comm_members):
            members = comm_members[cid]
            tag_votes: Counter = Counter()
            for m in members:
                tag_votes.update({t: 2 for t in m["tags"]})
                tag_votes.update({t: 1 for t in m["autoTags"]})
            name = None
            if len(members) > 1:
                ranked = [t for t, c in sorted(tag_votes.items(), key=lambda kv: (-kv[1], kv[0])) if c >= 3]
                name = next((t for t in ranked if t not in used_names), None)
            if not name:
                hub = max(members, key=lambda m: (m["degree"], m["title"]))
                name = hub["title"]
            used_names.add(name)
            communities.append({"id": cid, "name": name.replace("-", " "), "size": len(members)})

        # tag + folder summaries ---------------------------------------------------
        tag_counts: dict[str, dict] = {}
        for n in notes:
            for t in n.tags:
                tag_counts.setdefault(t, {"tag": t, "explicit": 0, "auto": 0})["explicit"] += 1
            for a in self.auto[n.id]:
                tag_counts.setdefault(a["tag"], {"tag": a["tag"], "explicit": 0, "auto": 0})["auto"] += 1
        folders = sorted({n.folder for n in notes})

        counts = Counter(e["type"] for e in edges)
        self._graph_json = {
            "root": self.root.name,
            "nodes": nodes,
            "edges": edges,
            "tags": sorted(tag_counts.values(), key=lambda t: (-(t["explicit"] + t["auto"]), t["tag"])),
            "folders": folders,
            "communities": communities,
            "stats": {
                "notes": len(notes), "ghosts": len(ghosts),
                "links": counts["link"], "mentions": counts["mention"], "similar": counts["similar"],
                "orphans": sum(1 for nd in nodes if nd["kind"] == "note" and degree[nd["id"]] == 0),
                "tags": sum(1 for t in tag_counts.values() if t["explicit"]),
                "autoTags": sum(len(v) for v in self.auto.values()),
                "words": sum(n.words for n in notes),
            },
        }

        # search --------------------------------------------------------------------
        self._search = SearchIndex([
            {"id": n.id, "title": n.title, "aliases": n.aliases, "folder": n.folder,
             "tags": list(dict.fromkeys(n.tags + [a["tag"] for a in self.auto[n.id]])),
             "headings": [h for _, h in n.headings], "plain": n.plain}
            for n in notes
        ])

    # ------------------------------------------------------------------ public API
    def graph(self) -> dict:
        with self._lock:
            self.refresh()
            return self._graph_json

    def search(self, q: str, limit: int = 25) -> dict:
        with self._lock:
            self.refresh()
            return self._search.search(q, limit)

    def _title(self, nid: str) -> str:
        n = self.notes.get(nid)
        if n:
            return n.title
        for nd in self._graph_json["nodes"]:
            if nd["id"] == nid:
                return nd["title"]
        return nid

    def note(self, nid: str) -> dict | None:
        with self._lock:
            self.refresh()
            n = self.notes.get(nid)
            if not n:
                return None
            outgoing, seen = [], set()
            for it in self.link_items[nid]:
                if it["target"] in seen or it["target"] == nid:
                    continue
                seen.add(it["target"])
                outgoing.append({"id": it["target"], "title": self._title(it["target"]), "exists": it["exists"]})
            backlinks, seen = [], set()
            for src, items in self.link_items.items():
                if src != nid and src not in seen and any(it["target"] == nid for it in items):
                    seen.add(src)
                    backlinks.append({"id": src, "title": self.notes[src].title})
            backlinks.sort(key=lambda b: b["title"].lower())
            return {
                "id": n.id, "title": n.title, "path": n.path, "folder": n.folder, "words": n.words,
                "aliases": n.aliases, "tags": n.tags, "autoTags": self.auto[nid],
                "meta": {k: v for k, v in n.meta.items() if k not in ("title", "aliases", "alias", "tags", "tag")},
                "body": n.body.strip("\n"),
                "links": self.link_items[nid],
                "outgoing": outgoing,
                "backlinks": backlinks,
                "suggestions": [{**m, "title": self._title(m["target"])} for m in self.mentions.get(nid, [])],
                "mentionedBy": [{**m, "title": self._title(m["id"])}
                                for m in sorted(self.mentioned_by.get(nid, []), key=lambda m: -m["count"])],
                "related": [{"id": o, "title": self._title(o), "weight": w} for o, w in self.sim.get(nid, [])],
            }
