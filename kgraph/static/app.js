/* kgraph front end: D3 force graph + search + filters + note detail. No build step. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const { esc } = MD;
  const TAB = d3.schemeTableau10;
  const ZOOM_LABELS = 2.2;   // zoom level at which every label becomes visible
  const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  // ------------------------------------------------------------------ state
  const S = {
    data: null, rawById: new Map(), simNodes: new Map(),
    nodes: [], links: [], adj: new Map(),
    sel: null, hover: null, matched: null, hlWords: [], k: 1,
    detailCache: new Map(), folderColor: () => '#888',
    f: {
      link: true, mention: true, similar: true, ghost: true, orphans: true,
      sim: 0.12, minDeg: 0, depth: 0,
      tags: new Set(), tagMode: 'any', auto: true,
      folders: new Set(), comms: new Set(),
      color: 'community', labels: 'hubs', charge: 320, dist: 1,
    },
  };
  window.__kg = S; // handy for debugging / tests

  async function api(path, opts) {
    const r = await fetch(path, opts);
    if (!r.ok) throw new Error(path + ' → ' + r.status);
    return r.json();
  }
  const fail = e => { console.error(e); const el = $('#empty'); el.hidden = false; el.textContent = 'Error: ' + e.message; };

  // ------------------------------------------------------------------ svg + simulation
  const svg = d3.select('#graph');
  svg.append('defs').append('marker').attr('id', 'arrow').attr('viewBox', '0 -5 10 10')
    .attr('refX', 9).attr('refY', 0).attr('markerWidth', 6).attr('markerHeight', 6).attr('orient', 'auto')
    .append('path').attr('d', 'M0,-4L10,0L0,4');
  const gRoot = svg.append('g');
  const gLinks = gRoot.append('g');
  const gNodes = gRoot.append('g');

  const zoom = d3.zoom().scaleExtent([0.1, 8]).on('zoom', ev => {
    gRoot.attr('transform', ev.transform);
    S.k = ev.transform.k;
    svg.style('--k', S.k).classed('zoomed', S.k > ZOOM_LABELS);
  });
  svg.call(zoom).on('dblclick.zoom', null);
  svg.on('click', ev => { if (ev.target === svg.node()) select(null); });

  const sim = d3.forceSimulation()
    .force('link', d3.forceLink().id(d => d.id))
    .force('charge', d3.forceManyBody())
    .force('collide', d3.forceCollide())
    .force('x', d3.forceX(0))
    .force('y', d3.forceY(0))
    .on('tick', ticked);

  const BASE_DIST = { link: 80, mention: 110, similar: 140 };
  function updateForces() {
    const f = S.f;
    sim.force('link').distance(d => BASE_DIST[d.type] * f.dist)
      .strength(d => d.type === 'link' ? 0.5 : d.type === 'mention' ? 0.22 : 0.03 + d.weight * 0.35);
    sim.force('charge').strength(-f.charge).distanceMax(650);
    sim.force('collide').radius(d => d.r + 3);
    // isolated nodes have no links to hold them, so give them stronger gravity
    const g = d => d.vdeg === 0 ? 0.16 : 0.04;
    sim.force('x').strength(g);
    sim.force('y').strength(g);
  }

  const drag = d3.drag()
    .on('start', (ev, d) => { if (!ev.active) sim.alphaTarget(0.25).restart(); d.fx = d.x; d.fy = d.y; })
    .on('drag', (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
    .on('end', (ev, d) => { if (!ev.active) sim.alphaTarget(0); d.fx = null; d.fy = null; });

  function ticked() {
    if (!S.linkSel) return;
    S.linkSel
      .attr('x1', d => d.source.x).attr('y1', d => d.source.y)
      .attr('x2', d => endpoint(d, 'x')).attr('y2', d => endpoint(d, 'y'));
    S.nodeSel.attr('transform', d => `translate(${d.x},${d.y})`);
  }
  function endpoint(d, axis) {
    const dx = d.target.x - d.source.x, dy = d.target.y - d.source.y;
    const len = Math.hypot(dx, dy) || 1;
    const off = (d.type === 'link' && !d.mutual) ? d.target.r + 2 : 0;
    return axis === 'x' ? d.target.x - dx / len * off : d.target.y - dy / len * off;
  }

  // ------------------------------------------------------------------ colours
  function communityColor(c) {
    const base = TAB[c % 10];
    return c < 10 ? base : d3.color(base).darker(0.5 * Math.floor(c / 10)).formatHex();
  }
  function colorOf(d) {
    if (d.kind === 'ghost') return 'none';
    return S.f.color === 'folder' ? S.folderColor(d.folder) : communityColor(d.community);
  }

  // ------------------------------------------------------------------ filtering
  function computeVisible() {
    const f = S.f, D = S.data;
    const sel = [...f.tags];
    const tagsOf = n => f.auto ? n.tags.concat(n.autoTags) : n.tags;

    const ok = n => {
      if (f.comms.size && !f.comms.has(n.community)) return false;
      if (n.kind === 'ghost') return f.ghost && sel.length === 0;
      if (!f.folders.has(n.folder)) return false;
      if (sel.length) {
        const have = new Set(tagsOf(n));
        return f.tagMode === 'all' ? sel.every(t => have.has(t)) : sel.some(t => have.has(t));
      }
      return true;
    };
    const linksFor = ids => D.edges.filter(e =>
      f[e.type] && (e.type !== 'similar' || e.weight >= f.sim) && ids.has(e.source) && ids.has(e.target));
    const degreeOf = (ids, links) => {
      const deg = new Map([...ids].map(i => [i, 0]));
      links.forEach(e => { deg.set(e.source, deg.get(e.source) + 1); deg.set(e.target, deg.get(e.target) + 1); });
      return deg;
    };

    let ids = new Set(D.nodes.filter(ok).map(n => n.id));
    let links = linksFor(ids);

    const minD = Math.max(f.minDeg, f.orphans ? 0 : 1);
    if (minD > 0) {                       // iterate to a fixed point == k-core
      for (;;) {
        const deg = degreeOf(ids, links);
        const keep = new Set([...ids].filter(i => deg.get(i) >= minD));
        if (keep.size === ids.size) break;
        ids = keep; links = linksFor(ids);
      }
    }
    if (f.depth > 0 && S.sel && ids.has(S.sel)) {   // ego network around the selection
      const nbrs = new Map();
      links.forEach(e => {
        (nbrs.get(e.source) || nbrs.set(e.source, []).get(e.source)).push(e.target);
        (nbrs.get(e.target) || nbrs.set(e.target, []).get(e.target)).push(e.source);
      });
      const seen = new Set([S.sel]);
      let frontier = [S.sel];
      for (let h = 0; h < f.depth; h++) {
        const next = [];
        frontier.forEach(i => (nbrs.get(i) || []).forEach(j => { if (!seen.has(j)) { seen.add(j); next.push(j); } }));
        frontier = next;
      }
      ids = seen; links = linksFor(ids);
    }

    const deg = degreeOf(ids, links);
    S.nodes = [...ids].map(id => {
      const raw = S.rawById.get(id);
      let n = S.simNodes.get(id);
      if (!n) { n = { x: (Math.random() - 0.5) * 320, y: (Math.random() - 0.5) * 320 }; S.simNodes.set(id, n); }
      Object.assign(n, raw);
      n.vdeg = deg.get(id);
      n.r = (raw.kind === 'ghost' ? 4.5 : 5.5) + 2.3 * Math.sqrt(n.vdeg);
      n.hub = false;
      return n;
    });
    const hubCut = Math.max(3, d3.quantile(S.nodes.map(n => n.vdeg).sort(d3.ascending), 0.8) || 0);
    const maxHubs = Math.max(6, Math.round(S.nodes.length * 0.22));   // keep default labelling readable
    S.nodes.slice().sort((a, b) => b.vdeg - a.vdeg).slice(0, maxHubs).forEach(n => { n.hub = n.vdeg >= hubCut; });

    S.links = links.map(e => ({
      source: e.source, target: e.target, type: e.type, weight: e.weight, mutual: e.mutual, dangling: e.dangling,
      key: e.type + '|' + e.source + '|' + e.target,
    }));
    S.adj = new Map(S.nodes.map(n => [n.id, new Set()]));
    S.links.forEach(l => { S.adj.get(l.source).add(l.target); S.adj.get(l.target).add(l.source); });
  }

  // ------------------------------------------------------------------ rendering
  function render() {
    S.linkSel = gLinks.selectAll('line.edge').data(S.links, d => d.key).join('line')
      .attr('class', d => `edge ${d.type}${d.dangling ? ' dangling' : ''}`)
      .attr('marker-end', d => d.type === 'link' && !d.mutual ? 'url(#arrow)' : null)
      .style('stroke-width', d => d.type === 'similar' ? (0.8 + d.weight * 5) + 'px' : null);

    S.nodeSel = gNodes.selectAll('g.node').data(S.nodes, d => d.id).join(enter => {
      const g = enter.append('g').attr('class', 'node');
      g.append('circle');
      g.append('text');
      return g;
    })
      .classed('ghost', d => d.kind === 'ghost')
      .classed('hub', d => d.hub)
      .call(drag)
      .on('click', (ev, d) => { ev.stopPropagation(); select(d.id); })
      .on('mouseenter', (ev, d) => { S.hover = d.id; showTip(ev, d); restyle(); })
      .on('mousemove', (ev, d) => showTip(ev, d))
      .on('mouseleave', () => { S.hover = null; $('#tooltip').hidden = true; restyle(); });

    S.nodeSel.select('circle').attr('r', d => d.r);
    S.nodeSel.select('text').text(d => d.title).attr('y', d => d.r + 12);
    styleNodes();
    svg.attr('class', 'labels-' + S.f.labels + (S.k > ZOOM_LABELS ? ' zoomed' : ''));
    ticked();
  }
  const styleNodes = () => S.nodeSel && S.nodeSel.select('circle').attr('fill', colorOf);

  function restyle() {
    if (!S.nodeSel) return;
    const m = S.matched;
    const focus = S.hover || (m ? null : S.sel);
    const nb = focus && S.adj.has(focus) ? new Set([focus, ...S.adj.get(focus)]) : null;
    S.nodeSel
      .classed('dim', d => (nb && !nb.has(d.id)) || (m && !nb && !m.has(d.id)))
      .classed('sel', d => d.id === S.sel)
      .classed('match', d => !!m && m.has(d.id))
      .classed('nb', d => !!nb && nb.has(d.id));
    S.linkSel
      .classed('hl', l => !!nb && (l.source.id === focus || l.target.id === focus))
      .classed('dim', l => nb ? !(l.source.id === focus || l.target.id === focus)
        : (m ? !(m.has(l.source.id) || m.has(l.target.id)) : false));
  }

  function showTip(ev, d) {
    const tip = $('#tooltip'), box = $('#stage').getBoundingClientRect();
    const tags = d.tags.slice(0, 5).map(t => '#' + esc(t)).join(' ');
    tip.innerHTML = d.kind === 'ghost'
      ? `<b>${esc(d.title)}</b><span class="m">Unresolved link — no such note yet</span>`
      : `<b>${esc(d.title)}</b><span class="m">${esc(d.folder || '(root)')} · ${d.vdeg} connection${d.vdeg === 1 ? '' : 's'}</span>` +
        (tags ? `<div class="m">${tags}</div>` : '') + `<div>${esc(d.snippet)}</div>`;
    tip.hidden = false;
    let x = ev.clientX - box.left + 14, y = ev.clientY - box.top + 14;
    x = Math.min(x, box.width - tip.offsetWidth - 8); y = Math.min(y, box.height - tip.offsetHeight - 8);
    tip.style.left = Math.max(4, x) + 'px'; tip.style.top = Math.max(4, y) + 'px';
  }

  function refresh(opts = {}) {
    computeVisible();
    sim.nodes(S.nodes);
    sim.force('link').links(S.links);
    updateForces();
    render();
    restyle();
    $('#empty').hidden = S.nodes.length > 0;
    if (!S.nodes.length) $('#empty').textContent = 'No notes match the current filters.';
    renderStats();
    if (opts.alpha !== 0) sim.alpha(opts.alpha ?? 0.35).restart();
  }

  function renderStats() {
    const st = S.data.stats;
    $('#stats').textContent = `${st.notes} notes · ${st.links} links · ${st.mentions} mentions` +
      (S.nodes.length !== S.data.nodes.length ? ` · showing ${S.nodes.length}` : '');
  }

  function fit(animate = true) {
    if (!S.nodes.length) return;
    const linked = S.nodes.filter(n => n.vdeg > 0);        // ignore stragglers when framing the main cluster
    const pool = linked.length >= 3 ? linked : S.nodes;
    const xs = pool.map(n => n.x), ys = pool.map(n => n.y);
    const [x0, x1] = d3.extent(xs), [y0, y1] = d3.extent(ys);
    const w = svg.node().clientWidth, h = svg.node().clientHeight;
    const k = Math.min(1.4, w / (x1 - x0 + 160), h / (y1 - y0 + 160));
    const t = d3.zoomIdentity.translate(w / 2, h / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
    (animate ? svg.transition().duration(450) : svg).call(zoom.transform, t);
  }
  function centerOn(id) {
    const n = S.simNodes.get(id);
    if (!n || n.x == null || !S.nodes.includes(n)) return;
    const w = svg.node().clientWidth, h = svg.node().clientHeight;
    const t = d3.zoomIdentity.translate(w / 2, h / 2).scale(Math.max(S.k, 1)).translate(-n.x, -n.y);
    svg.transition().duration(450).call(zoom.transform, t);
  }

  // ------------------------------------------------------------------ selection + detail
  async function select(id, opts = {}) {
    S.sel = id;
    history.replaceState(null, '', id ? '#n=' + encodeURIComponent(id) : location.pathname + location.search);
    if (S.f.depth > 0) refresh({ alpha: 0.5 }); else restyle();
    if (!id) { $('#detail').hidden = true; return; }
    await showDetail(id);
    if (opts.center) setTimeout(() => centerOn(id), 30);
  }

  async function showDetail(id) {
    const panel = $('#detail'), raw = S.rawById.get(id);
    panel.hidden = false;
    if (!raw) { panel.innerHTML = '<p class="empty-note">This note no longer exists.</p>'; return; }
    if (raw.kind === 'ghost') { panel.innerHTML = ghostHTML(raw); panel.scrollTop = 0; return; }
    try {
      let n = S.detailCache.get(id);
      if (!n) { n = await api('/api/note?id=' + encodeURIComponent(id)); S.detailCache.set(id, n); }
      if (S.sel !== id) return;                       // user moved on while loading
      panel.innerHTML = detailHTML(n);
      panel.scrollTop = 0;
    } catch (e) { fail(e); }
  }

  const noteLink = (id, title, exists = true) =>
    `<a data-id="${esc(id)}" class="${exists ? '' : 'ghost'}" tabindex="0" role="link">${esc(title)}</a>`;
  const chip = (t, cls = '', title = '') =>
    `<span class="chip ${cls}${S.f.tags.has(t) ? ' on' : ''}" data-tag="${esc(t)}" title="${esc(title)}">${esc(t)}</span>`;
  const section = (title, count, hint, inner) => count
    ? `<h3 class="sec">${title} <span class="count">${count}</span></h3>${hint ? `<p class="hint">${hint}</p>` : ''}<ul class="item-list">${inner}</ul>` : '';
  const markIn = (text, surface) => {
    const e = esc(text);
    return surface ? e.replace(new RegExp(escRe(esc(surface)), 'i'), m => `<mark>${m}</mark>`) : e;
  };

  function detailHTML(n) {
    const linkMap = {};
    n.links.forEach(l => { linkMap[esc(l.raw)] = { target: l.target, exists: l.exists }; });
    const autoChips = n.autoTags.map(a => chip(a.tag, 'auto', `auto-tag (${a.source}, score ${a.score})`)).join('');
    // the panel already shows the title, so drop a leading "# Title" line from the body
    const lead = n.body.match(/^\s*#\s+(.+?)\s*#*\s*(?:\n|$)/);
    const body = lead && lead[1].replace(/[*_`]/g, '').trim().toLowerCase() === n.title.trim().toLowerCase()
      ? n.body.slice(lead[0].length) : n.body;
    return `
      <header><h1>${esc(n.title)}</h1><button class="icon" id="d-close" title="Close (Esc)" aria-label="Close">✕</button></header>
      <div class="path">${esc(n.path)} · ${n.words} words</div>
      ${n.aliases.length ? `<p class="hint">Also known as: ${n.aliases.map(esc).join(', ')}</p>` : ''}
      <div class="tagrow">${n.tags.map(t => chip(t)).join('')}${autoChips}</div>
      <div class="tagrow"><button id="d-focus">Focus neighbourhood</button><button id="d-center">Centre in graph</button></div>
      <div class="body">${MD.render(body, linkMap)}</div>
      ${section('Links to', n.outgoing.length, '', n.outgoing.map(o => `<li>${noteLink(o.id, o.title, o.exists)}</li>`).join(''))}
      ${section('Linked from', n.backlinks.length, '', n.backlinks.map(o => `<li>${noteLink(o.id, o.title)}</li>`).join(''))}
      ${section('Suggested links', n.suggestions.length, 'This note mentions these concepts without linking them.',
        n.suggestions.map(s => `<li>${noteLink(s.target, s.title)}<span class="w">×${s.count}</span><div class="snip">${markIn(s.snippet, s.surface)}</div></li>`).join(''))}
      ${section('Mentioned elsewhere', n.mentionedBy.length, 'These notes talk about this concept without linking to it.',
        n.mentionedBy.map(s => `<li>${noteLink(s.id, s.title)}<span class="w">×${s.count}</span><div class="snip">${markIn(s.snippet, s.surface)}</div></li>`).join(''))}
      ${section('Related by content', n.related.length, 'Closest notes by TF-IDF cosine similarity.',
        n.related.map(r => `<li>${noteLink(r.id, r.title)}<span class="w">${r.weight.toFixed(2)}</span></li>`).join(''))}`;
  }

  function ghostHTML(g) {
    const from = [...new Set(S.data.edges.filter(e => e.target === g.id).map(e => e.source))];
    return `<header><h1>${esc(g.title)}</h1><button class="icon" id="d-close" aria-label="Close">✕</button></header>
      <div class="path">unresolved link</div>
      <p class="hint">No note with this title, alias or filename exists. Create <code>${esc(g.title)}.md</code> to fill the gap.</p>
      ${section('Referenced from', from.length, '', from.map(i => `<li>${noteLink(i, S.rawById.get(i)?.title || i)}</li>`).join(''))}`;
  }

  $('#detail').addEventListener('click', ev => {
    const a = ev.target.closest('[data-id]');
    if (a) { ev.preventDefault(); return select(a.dataset.id, { center: true }); }
    const t = ev.target.closest('[data-tag]');
    if (t) { ev.preventDefault(); return toggleTag(t.dataset.tag); }
    if (ev.target.closest('#d-close')) return select(null);
    if (ev.target.closest('#d-center')) return centerOn(S.sel);
    if (ev.target.closest('#d-focus')) {
      if (S.f.depth === 0) { S.f.depth = 1; $('#f-depth').value = '1'; }
      refresh({ alpha: 0.6 }); setTimeout(() => fit(), 500);
    }
  });
  $('#detail').addEventListener('keydown', ev => {
    if (ev.key === 'Enter' && ev.target.dataset && ev.target.dataset.id) select(ev.target.dataset.id, { center: true });
  });

  // ------------------------------------------------------------------ search
  let searchTimer = null, searchSeq = 0, activeIdx = -1;
  $('#q').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(runSearch, 120); });
  $('#q').addEventListener('keydown', ev => {
    const items = [...document.querySelectorAll('#results li')];
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      activeIdx = Math.max(0, Math.min(items.length - 1, activeIdx + (ev.key === 'ArrowDown' ? 1 : -1)));
      items.forEach((li, i) => li.classList.toggle('active', i === activeIdx));
      items[activeIdx]?.scrollIntoView({ block: 'nearest' });
    } else if (ev.key === 'Enter' && items.length) {
      select(items[Math.max(activeIdx, 0)].dataset.id, { center: true });
    }
  });

  async function runSearch() {
    const q = $('#q').value.trim();
    if (!q) { S.matched = null; $('#sec-results').hidden = true; restyle(); return; }
    const seq = ++searchSeq;
    try {
      const r = await api('/api/search?q=' + encodeURIComponent($('#q').value) + '&limit=40');
      if (seq !== searchSeq) return;
      S.matched = new Set(r.results.map(x => x.id));
      S.hlWords = r.highlight;
      renderResults(r);
      restyle();
    } catch (e) { fail(e); }
  }
  function highlight(text, words) {
    let h = esc(text);
    if (!words.length) return h;
    const rx = new RegExp('\\b(?:' + words.map(w => escRe(esc(w))).join('|') + ')\\w*', 'gi');
    return h.replace(rx, m => `<mark>${m}</mark>`);
  }
  function renderResults(r) {
    activeIdx = -1;
    $('#sec-results').hidden = false;
    $('#result-count').textContent = r.total ? `(${r.total})` : '';
    $('#results').innerHTML = r.results.length ? r.results.map(x => `
      <li data-id="${esc(x.id)}"><span class="t">${highlight(x.title, r.highlight)}</span><span class="f">${esc(x.folder || '')}</span>
      <div class="s">${highlight(x.snippet, r.highlight)}</div></li>`).join('')
      : '<li class="muted">No matches.</li>';
  }
  $('#results').addEventListener('click', ev => {
    const li = ev.target.closest('li[data-id]');
    if (li) select(li.dataset.id, { center: true });
  });

  // ------------------------------------------------------------------ sidebar lists
  function renderTags() {
    const filter = $('#tag-q').value.trim().toLowerCase();
    const cnt = new Map();
    S.data.nodes.forEach(n => {
      n.tags.forEach(t => { const e = cnt.get(t) || cnt.set(t, { t, ex: 0, au: 0 }).get(t); e.ex++; });
      if (S.f.auto) n.autoTags.forEach(t => { const e = cnt.get(t) || cnt.set(t, { t, ex: 0, au: 0 }).get(t); e.au++; });
    });
    S.f.tags.forEach(t => { if (!cnt.has(t)) cnt.set(t, { t, ex: 0, au: 0 }); });
    const list = [...cnt.values()]
      .filter(e => !filter || e.t.includes(filter))
      .sort((a, b) => (S.f.tags.has(b.t) - S.f.tags.has(a.t)) || (b.ex + b.au) - (a.ex + a.au) || a.t.localeCompare(b.t))
      .slice(0, 90);
    $('#taglist').innerHTML = list.map(e =>
      `<span class="chip ${e.ex ? '' : 'auto'}${S.f.tags.has(e.t) ? ' on' : ''}" data-tag="${esc(e.t)}">${esc(e.t)}<i>${e.ex + e.au}</i></span>`).join('')
      || '<span class="muted">No tags</span>';
    $('#tags-clear').hidden = S.f.tags.size === 0;
  }
  function toggleTag(t) {
    S.f.tags.has(t) ? S.f.tags.delete(t) : S.f.tags.add(t);
    renderTags(); refresh();
    if (S.sel) showDetail(S.sel);
  }
  $('#taglist').addEventListener('click', ev => { const c = ev.target.closest('[data-tag]'); if (c) toggleTag(c.dataset.tag); });
  $('#tags-clear').addEventListener('click', () => { S.f.tags.clear(); renderTags(); refresh(); });
  $('#tag-q').addEventListener('input', renderTags);

  function renderFolders() {
    const counts = d3.rollup(S.data.nodes.filter(n => n.kind === 'note'), v => v.length, n => n.folder);
    $('#folderlist').innerHTML = S.data.folders.map(f => `
      <label class="row"><input type="checkbox" data-folder="${esc(f)}" ${S.f.folders.has(f) ? 'checked' : ''}>
      <span class="dot" style="width:10px;height:10px;border-radius:50%;background:${S.folderColor(f)}"></span>
      ${esc(f || '(root)')} <small>${counts.get(f) || 0}</small></label>`).join('');
  }
  $('#folderlist').addEventListener('change', ev => {
    const cb = ev.target.closest('[data-folder]');
    if (!cb) return;
    cb.checked ? S.f.folders.add(cb.dataset.folder) : S.f.folders.delete(cb.dataset.folder);
    refresh();
  });

  function renderComms() {
    $('#commlist').innerHTML = S.data.communities.map(c => `
      <div class="list-row${S.f.comms.has(c.id) ? ' on' : ''}${S.f.comms.size && !S.f.comms.has(c.id) ? ' off' : ''}" data-comm="${c.id}">
        <span class="dot" style="background:${communityColor(c.id)}"></span>${esc(c.name)}<span class="n">${c.size}</span></div>`).join('');
    $('#comm-clear').hidden = S.f.comms.size === 0;
  }
  $('#commlist').addEventListener('click', ev => {
    const row = ev.target.closest('[data-comm]');
    if (!row) return;
    const id = +row.dataset.comm;
    S.f.comms.has(id) ? S.f.comms.delete(id) : S.f.comms.add(id);
    renderComms(); refresh();
  });
  $('#comm-clear').addEventListener('click', () => { S.f.comms.clear(); renderComms(); refresh(); });

  // ------------------------------------------------------------------ controls
  function bind(sel, key, kind, after) {
    $(sel).addEventListener('input', e => {
      const v = kind === 'check' ? e.target.checked : kind === 'num' ? +e.target.value : e.target.value;
      S.f[key] = v;
      (after || (() => refresh()))(v);
    });
  }
  ['link', 'mention', 'similar', 'ghost', 'orphans'].forEach(k => bind('#f-' + k, k, 'check'));
  bind('#f-sim', 'sim', 'num', v => { $('#v-sim').textContent = v.toFixed(2); refresh(); });
  bind('#f-deg', 'minDeg', 'num', v => { $('#v-deg').textContent = v; refresh(); });
  bind('#f-depth', 'depth', 'num', () => { refresh({ alpha: 0.6 }); setTimeout(() => fit(), 500); });
  bind('#f-auto', 'auto', 'check', () => { renderTags(); refresh(); });
  bind('#tag-mode', 'tagMode', 'str');
  bind('#f-color', 'color', 'str', () => { styleNodes(); });
  bind('#f-labels', 'labels', 'str', v => svg.attr('class', 'labels-' + v + (S.k > ZOOM_LABELS ? ' zoomed' : '')));
  bind('#f-charge', 'charge', 'num', v => { $('#v-charge').textContent = v; updateForces(); sim.alpha(0.5).restart(); });
  bind('#f-dist', 'dist', 'num', v => { $('#v-dist').textContent = v.toFixed(1) + '×'; updateForces(); sim.alpha(0.5).restart(); });

  $('#btn-fit').addEventListener('click', () => fit());
  $('#btn-sidebar').addEventListener('click', () => $('main').classList.toggle('no-sidebar'));
  $('#btn-reheat').addEventListener('click', () => {
    S.nodes.forEach(n => { n.x = (Math.random() - 0.5) * 320; n.y = (Math.random() - 0.5) * 320; n.vx = n.vy = 0; });
    sim.alpha(1).restart(); setTimeout(() => fit(), 900);
  });
  $('#btn-reload').addEventListener('click', async () => {
    try { await api('/api/reindex', { method: 'POST' }); await load(false); } catch (e) { fail(e); }
  });

  window.addEventListener('keydown', ev => {
    const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName);
    if (ev.key === '/' && !typing) { ev.preventDefault(); $('#q').focus(); $('#q').select(); }
    else if (ev.key === 'Escape') {
      if ($('#q').value) { $('#q').value = ''; runSearch(); }
      else if (S.sel) select(null);
      document.activeElement.blur?.();
    }
  });
  window.addEventListener('hashchange', () => {
    const m = location.hash.match(/^#n=(.+)$/);
    const id = m ? decodeURIComponent(m[1]) : null;
    if (id !== S.sel) select(id, { center: true });
  });

  // ------------------------------------------------------------------ load
  async function load(initial) {
    try {
      const data = await api('/api/graph');
      S.data = data;
      S.rawById = new Map(data.nodes.map(n => [n.id, n]));
      for (const id of [...S.simNodes.keys()]) if (!S.rawById.has(id)) S.simNodes.delete(id);
      S.detailCache.clear();
      const known = new Set(S.f.folders);
      if (initial) S.f.folders = new Set(data.folders);
      else data.folders.forEach(f => { if (!known.has(f)) S.f.folders.add(f); });
      const fcol = d3.scaleOrdinal(TAB).domain(data.folders);
      S.folderColor = f => fcol(f);
      $('#root-name').textContent = '· ' + data.root;
      renderTags(); renderFolders(); renderComms();
      refresh({ alpha: initial ? 0 : 0.4 });
      if (initial) {
        sim.stop();
        for (let i = 0; i < 260; i++) sim.tick();   // pre-warm so the first paint is already settled
        ticked(); fit(false);
        const m = location.hash.match(/^#n=(.+)$/);
        if (m) select(decodeURIComponent(m[1]), { center: true });
      } else if (S.sel) showDetail(S.sel);
    } catch (e) { fail(e); }
  }
  load(true);
})();
