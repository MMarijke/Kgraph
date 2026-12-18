# kgraph — markdown knowledge graph

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml) ![python](https://img.shields.io/badge/python-3.9%E2%80%933.13-blue) ![license](https://img.shields.io/badge/license-MIT-green)

Point it at a folder of markdown notes and get an interactive graph in your browser: explicit links,
*unlinked* concept mentions, text-similarity edges, auto-tags, communities, full-text search and filters.
Everything runs locally. **Python backend uses only the standard library** (no `pip install`); the front end is
plain JavaScript + D3 v7, vendored in `kgraph/static/vendor/` so it works offline.

```bash
pip install .                    # or, without installing: python -m kgraph ...
kgraph demo --open               # try it on the bundled example notes -> http://127.0.0.1:8765/
kgraph serve ~/my-notes --open   # your own folder of .md files (default: current directory)
```

Python 3.9–3.13, tested in CI. The folder is re-scanned automatically when files change (or press **Rescan**).

## What it does

| Requirement | How |
|---|---|
| **Parse markdown** | Front-matter (`title`, `aliases`, `tags`), headings, `[[wikilinks]]` (with `#heading` and `\|alias`), relative `[text](other.md)` links, inline `#tags`. Code blocks/inline code are ignored. |
| **Detect linked concepts** | Explicit links are resolved by title, alias, filename or path. Links with no target become dashed **unresolved** nodes. Plain-text mentions of another note's title/alias that *aren't* linked are detected too (**Suggested links** / **Mentioned elsewhere** in the detail panel, amber dashed edges). Short all-caps surfaces such as `ANN` must match case-exactly. |
| **Auto-tagging** | Two sources, shown as dashed chips: *vocab* (a tag used elsewhere that this note clearly discusses) and *keyword* (TF-IDF over 1–3-word phrases, boosted by headings and **bold**). A note's own title is never suggested. |
| **Interactive graph** | D3 force layout: zoom/pan, drag, hover to highlight neighbours, click to open a note, pre-warmed layout, labels sized constant on screen. Colour by community (modularity clustering) or folder. |
| **Search** | BM25 across title/aliases/tags/headings/body, with typeahead prefixes, `"exact phrases"`, `tag:x`, `folder:y`. Matches are highlighted in the graph and in snippets. `/` focuses search, ↑/↓/Enter navigate results. |
| **Graph filtering** | Edge types, similarity threshold, min. connections (k-core), hide isolated notes, tags (any/all, with or without auto-tags), folders, communities, and an **N-hop neighbourhood** focus around the selected note. |

## Writing notes

```markdown
---
title: Hebbian Learning
aliases: [Hebb's rule]
tags: [neuroscience, learning-theory]
---
# Hebbian Learning
Strengthens a [[Synapse]] when neurons fire together (see [LTP](long-term-potentiation.md)). #plasticity
```

Link targets match case-insensitively and treat spaces, hyphens and underscores alike.

## Edge types

* **link** (solid, arrow) – you wrote it. Mutual links are drawn without arrowheads.
* **mention** (amber dashed) – note A names note B but doesn't link to it. A candidate link to add.
* **similar** (dotted) – cosine similarity of TF-IDF vectors; each note keeps its top 4 partners. Only shown
  between notes that aren't already linked or mentioned, so these are "you might want to connect these" edges.

## HTTP API

`GET /api/graph` · `GET /api/search?q=&limit=` · `GET /api/note?id=` · `POST /api/reindex`.
`kgraph export <folder> -o graph.json` writes the same graph as JSON; `kgraph stats <folder>` prints a summary.

## Layout

```
kgraph/parser.py     markdown → Note (front-matter, links, tags, plain text)
kgraph/analysis.py   auto-tagging, unlinked-mention detection, TF-IDF similarity
kgraph/graph.py      link resolution, edges, communities (Louvain local-moving), note details
kgraph/search.py     BM25 index + query operators
kgraph/server.py     stdlib HTTP server + JSON API
kgraph/static/       index.html, app.js (D3 graph/UI), markdown.js (safe renderer), style.css
kgraph/example_notes/  example dataset (24 notes: neuroscience ↔ machine learning), used by `kgraph demo`
tests/               unit/API tests + headless-browser check
```

## Tests

```bash
python -m unittest discover -s tests -v          # 11 unit + API tests, stdlib only
pip install -e ".[dev]" && playwright install chromium
python tests/e2e_check.py                        # drives the real UI, writes screenshots to /tmp/kg_shots
```

## Design notes and limits

* **Local only.** The server binds to `127.0.0.1`, rejects foreign `Host` headers (DNS-rebinding guard), serves
  only the `static/` folder, and looks notes up by ID rather than by file path. The app is **read-only**: it never
  modifies your notes.
* **Markdown is escaped before rendering**, so a hostile note can't inject script into the detail panel.
* **Auto-tags are a transparent heuristic, not a language model.** They get better with more and longer notes;
  on very short notes they will include some weak words. Hover a dashed chip to see its source and score.
* **Scale.** Build cost is roughly 9 ms per 230-word note (≈13 s for 1,500 notes / 350k words), and only reruns
  when files change. Above 150 notes similarity uses each note's 60 strongest terms (approximate). The SVG renderer
  is comfortable to ~1,000 nodes; beyond that, filter first (tags, folders, focus mode) or switch the renderer to canvas.
* The stemmer only folds plurals, and mention detection is title/alias based; it won't find paraphrases.
* Possible next steps: one-click "insert [[link]]" for suggested links, canvas rendering for very large vaults,
  YAML via PyYAML for exotic front-matter.

## License

MIT, see [LICENSE](LICENSE). Bundles D3 (ISC). Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
