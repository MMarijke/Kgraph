# Changelog

## 1.0.0

* Markdown parsing: front-matter, headings, `[[wikilinks]]`, relative markdown links, inline `#tags`.
* Concept detection: link resolution by title / alias / filename, unresolved links, unlinked-mention detection.
* Auto-tagging (vocabulary reuse + TF-IDF phrases), TF-IDF similarity edges, modularity communities.
* BM25 search with prefix typeahead, phrases, `tag:` and `folder:` operators.
* Interactive D3 front end with filtering, neighbourhood focus and a note detail panel.
* CLI: `serve`, `demo`, `export`, `stats`. Bundled example notes.
