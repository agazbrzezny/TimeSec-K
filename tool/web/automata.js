/* Source-backed NTA automata viewer. Deliberately never pretends solver witnesses. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const esc = (value) =>
    String(value ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    );
  let cache = null;
  let currentModel = '';
  const ns = 'http://www.w3.org/2000/svg';
  function svgEl(tag, attrs = {}, text = null) {
    const el = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([name, val]) => el.setAttribute(name, String(val)));
    if (text !== null) el.textContent = String(text);
    return el;
  }
  function draw(model) {
    const host = $('automatonGraph');
    host.replaceChildren();
    const edges = $('automatonTransitions');
    edges.replaceChildren();
    const locations = model.locations || [];
    if (!locations.length) {
      host.textContent = 'This component has no parsed locations.';
      return;
    }
    const reserved = new Set(model.reserved_fail_locations || []);
    const shown = locations.slice(0, 20);
    const xLoc = new Map(shown.map((n, i) => [n, 64 + i * 112]));
    const width = Math.max(350, shown.length * 112 + 30);
    const height = 205;
    const svg = svgEl('svg', {
      viewBox: `0 0 ${width} ${height}`,
      width,
      height,
      'aria-label': `States and transitions for automaton ${model.id}`,
    });
    const defs = svgEl('defs');
    const arrow = svgEl('marker', {
      id: 'head-' + model.id,
      viewBox: '0 0 10 10',
      refX: 9,
      refY: 5,
      markerWidth: 6,
      markerHeight: 6,
      orient: 'auto-start-reverse',
    });
    arrow.appendChild(svgEl('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: '#004488' }));
    defs.appendChild(arrow);
    svg.appendChild(defs);
    for (const [i, t] of (model.transitions || []).entries()) {
      if (!xLoc.has(t.from) || !xLoc.has(t.to)) continue;
      const x1 = xLoc.get(t.from),
        x2 = xLoc.get(t.to);
      let d, ly;
      if (x1 === x2) {
        d = `M ${x1 - 13} 95 C ${x1 - 62} 13, ${x1 + 55} 9, ${x1 + 15} 95`;
        ly = 40;
      } else if (x2 < x1) {
        d = `M ${x1 - 15} 128 Q ${(x1 + x2) / 2} 186 ${x2 + 15} 128`;
        ly = 170;
      } else {
        d = `M ${x1 + 15} 111 Q ${(x1 + x2) / 2} ${i % 2 === 0 ? 78 : 60} ${x2 - 15} 111`;
        ly = i % 2 === 0 ? 83 : 62;
      }
      svg.appendChild(
        svgEl('path', {
          d,
          fill: 'none',
          stroke: '#004488',
          'stroke-width': 1.5,
          'marker-end': `url(#head-${model.id})`,
        }),
      );
      if (model.transitions.length <= 13) {
        svg.appendChild(
          svgEl(
            'text',
            { x: (x1 + x2) / 2, y: ly, 'text-anchor': 'middle', 'font-size': 10, fill: '#004488' },
            'L' + t.label,
          ),
        );
      }
    }
    for (const n of shown) {
      const x = xLoc.get(n);
      const idle = reserved.has(n);
      svg.appendChild(
        svgEl('circle', {
          cx: x,
          cy: 112,
          r: 20,
          fill: idle ? '#f4e3e7' : n === locations[0] ? '#9db3cc' : '#fff',
          stroke: idle ? '#bb5566' : '#004488',
          'stroke-width': 2,
          ...(idle ? { 'stroke-dasharray': '4 3' } : {}),
        }),
      );
      svg.appendChild(
        svgEl(
          'text',
          {
            x,
            y: 116,
            'text-anchor': 'middle',
            'font-size': 12,
            'font-family': 'monospace',
            fill: idle ? '#bb5566' : '#004488',
          },
          's' + n,
        ),
      );
      if (idle)
        svg.appendChild(
          svgEl(
            'text',
            { x, y: 150, 'text-anchor': 'middle', 'font-size': 9, fill: '#bb5566' },
            'unused FAIL',
          ),
        );
    }
    host.appendChild(svg);
    const out = (model.transitions || []).slice(0, 80);
    for (const t of out) {
      const row = document.createElement('div');
      row.className = 'auto-edge';
      row.innerHTML = `<span>s${t.from} → s${t.to}</span><b>L${t.label}</b><span class="edge-details">${esc(t.details || 'No guard/reset specified')}</span>`;
      edges.appendChild(row);
    }
    if (reserved.size) {
      const note = document.createElement('div');
      note.className = 'viewer-note';
      note.textContent =
        'The dashed FAIL state is an unused placeholder in an older generated model. The .nta file contains NO incoming transition to it. We never invent an s10 → s11 edge.';
      edges.prepend(note);
    }
    const other = (model.unreachable_locations || []).filter((n) => !reserved.has(n));
    if (other.length) {
      const note = document.createElement('div');
      note.className = 'viewer-note';
      note.textContent =
        'Unreachable from the initial state by graph structure: ' +
        other.map((n) => 's' + n).join(', ') +
        '. This is a structural check only, not a timed reachability proof.';
      edges.appendChild(note);
    }
    if (locations.length > shown.length) {
      const p = document.createElement('div');
      p.className = 'viewer-note';
      p.textContent = `Diagram shows first ${shown.length} of ${locations.length} locations; the transition table is source-based.`;
      edges.appendChild(p);
    }
  }
  function fill(data) {
    cache = data;
    const selector = $('automatonSelect');
    selector.replaceChildren();
    for (const a of data.automata) {
      const o = document.createElement('option');
      o.value = String(a.id);
      o.textContent = `${a.id} · ${a.type === 'execution' ? 'Execution' : 'Monitor'} · ${a.name.slice(0, 57)}`;
      selector.appendChild(o);
    }
    const start = data.automata.find((a) => a.type === 'execution') || data.automata[0];
    if (start) {
      selector.value = String(start.id);
      draw(start);
    } else $('automatonGraph').textContent = 'No automata parsed in this model.';
    $('automatonScope').textContent =
      `${data.source} · ${data.total_automata} automata. Static source specification only — not an execution witness from Z3.`;
    const messages = $('protocolMessages');
    messages.replaceChildren();
    const first = data.messages.filter((m) => m.session === 1).slice(0, 8);
    for (const step of first) {
      const el = document.createElement('div');
      el.className = 'protocol-message';
      el.innerHTML = `<strong>${esc(step.edge)} · step ${step.step}</strong><small>${esc(step.message)}</small><small>${esc(step.delay)}</small>`;
      messages.appendChild(el);
    }
    if (!first.length) messages.hidden = true;
    else messages.hidden = false;
  }
  async function load() {
    const model = $('modelSelect').value;
    const selectedEngine = document.querySelector('[data-engine].active')?.dataset.engine || 'tis';
    currentModel = model;
    $('automatonGraph').textContent = 'Reading the source .nta automata...';
    try {
      const response = await fetch(
        '/api/model?model=' +
          encodeURIComponent(model) +
          '&engine=' +
          encodeURIComponent(selectedEngine),
      );
      const result = await response.json();
      if (model !== currentModel) return;
      if (!response.ok) throw new Error(result.error || 'Model inspection failed');
      fill(result);
    } catch (error) {
      $('automatonGraph').textContent = error.message || String(error);
      $('automatonTransitions').replaceChildren();
    }
  }
  $('automatonSelect').addEventListener('change', () => {
    if (cache) {
      const a = cache.automata.find((item) => String(item.id) === $('automatonSelect').value);
      if (a) draw(a);
    }
  });
  $('modelSelect').addEventListener('change', load);
  document
    .querySelectorAll('[data-engine]')
    .forEach((button) => button.addEventListener('click', () => setTimeout(load, 0)));
  load();
})();
