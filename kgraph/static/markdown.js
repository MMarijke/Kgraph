/* Minimal, XSS-safe markdown renderer for the detail panel.
 * Everything is HTML-escaped first; only a fixed set of tags is ever emitted. */
(function (global) {
  'use strict';

  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = s => String(s).replace(/[&<>"']/g, c => ESC[c]);

  /** linkMap: escaped raw target -> {target, exists} (from /api/note `links`). */
  function inline(src, linkMap) {
    const stash = [];
    const keep = html => '\u0001' + (stash.push(html) - 1) + '\u0001';
    let s = esc(src);

    s = s.replace(/`([^`]+)`/g, (_, c) => keep('<code>' + c + '</code>'));

    s = s.replace(/\[\[([^\]|#]+?)(?:#([^\]|]+))?(?:\|([^\]]+))?\]\]/g, (_, t, h, a) => {
      const hit = linkMap[t.trim()];
      const label = (a || t).trim();
      if (!hit) return keep('<span class="wl ghost">' + label + '</span>');
      return keep('<a href="#" class="wl' + (hit.exists ? '' : ' ghost') + '" data-id="' + esc(hit.target) + '">' + label + '</a>');
    });

    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, text, url) => {
      const hit = linkMap[url.split('#')[0]];
      if (hit) return keep('<a href="#" class="wl' + (hit.exists ? '' : ' ghost') + '" data-id="' + esc(hit.target) + '">' + text + '</a>');
      if (/^(https?:\/\/|mailto:)/i.test(url)) {
        return keep('<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + text + '</a>');
      }
      return text;
    });

    s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/__([^_\n]+)__/g, '<strong>$1</strong>');
    s = s.replace(/(^|[^\w*])\*([^*\s][^*]*?)\*(?!\w)/g, '$1<em>$2</em>');
    s = s.replace(/(^|[^\w])_([^_\s][^_]*?)_(?!\w)/g, '$1<em>$2</em>');
    s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>');
    s = s.replace(/(^|[\s(])#([A-Za-z][\w\-/]*)/g,
      (_, pre, t) => pre + '<a href="#" class="itag" data-tag="' + t.toLowerCase() + '">#' + t + '</a>');

    return s.replace(/\u0001(\d+)\u0001/g, (_, i) => stash[+i]);
  }

  const RE = {
    fence: /^\s*(```|~~~)/,
    heading: /^(#{1,6})\s+(.*?)\s*#*\s*$/,
    hr: /^\s*([-*_])(\s*\1){2,}\s*$/,
    quote: /^\s*>/,
    list: /^(\s*)([-*+]|\d+[.)])\s+(.*)$/,
    table: /^\s*\|.*\|\s*$/,
    tableSep: /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/,
  };

  function render(src, linkMap) {
    linkMap = linkMap || {};
    const lines = String(src).replace(/\r\n?/g, '\n').split('\n');
    const out = [];
    const inl = s => inline(s, linkMap);
    const isBlockStart = l =>
      RE.fence.test(l) || RE.heading.test(l) || RE.hr.test(l) || RE.quote.test(l) || RE.list.test(l);
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      if (RE.fence.test(line)) {
        const fence = line.trim().slice(0, 3);
        const buf = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith(fence)) buf.push(lines[i++]);
        i++;
        out.push('<pre><code>' + esc(buf.join('\n')) + '</code></pre>');
        continue;
      }
      if (!line.trim()) { i++; continue; }

      let m = line.match(RE.heading);
      if (m) { const n = m[1].length; out.push('<h' + n + '>' + inl(m[2]) + '</h' + n + '>'); i++; continue; }
      if (RE.hr.test(line)) { out.push('<hr>'); i++; continue; }

      if (RE.quote.test(line)) {
        const buf = [];
        while (i < lines.length && RE.quote.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ''));
        out.push('<blockquote>' + inl(buf.join(' ')) + '</blockquote>');
        continue;
      }

      if (RE.table.test(line) && i + 1 < lines.length && RE.tableSep.test(lines[i + 1])) {
        const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
        const head = cells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && RE.table.test(lines[i])) rows.push(cells(lines[i++]));
        out.push('<table><thead><tr>' + head.map(c => '<th>' + inl(c) + '</th>').join('') + '</tr></thead><tbody>' +
          rows.map(r => '<tr>' + r.map(c => '<td>' + inl(c) + '</td>').join('') + '</tr>').join('') + '</tbody></table>');
        continue;
      }

      m = line.match(RE.list);
      if (m) {
        const ordered = /\d/.test(m[2]);
        const items = [];
        while (i < lines.length) {
          const lm = lines[i].match(RE.list);
          if (lm) { items.push(lm[3]); i++; }
          else if (/^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1] += ' ' + lines[i].trim(); i++; }
          else break;
        }
        const li = items.map(t => {
          const task = t.match(/^\[([ xX])\]\s+(.*)$/);
          if (task) return '<li class="task"><input type="checkbox" disabled' + (task[1] !== ' ' ? ' checked' : '') + '> ' + inl(task[2]) + '</li>';
          return '<li>' + inl(t) + '</li>';
        }).join('');
        out.push((ordered ? '<ol>' : '<ul>') + li + (ordered ? '</ol>' : '</ul>'));
        continue;
      }

      const buf = [];
      while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) buf.push(lines[i++].trim());
      out.push('<p>' + inl(buf.join(' ')) + '</p>');
    }
    return out.join('\n');
  }

  global.MD = { render, esc };
})(window);
