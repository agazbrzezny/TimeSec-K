/* Guided AAMAS demo: every displayed verdict comes from a fresh API response.
   The fixture importer pins atom meanings. The geometry is presentation only. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id),
    node = (tag, text, cls) => {
      const n = document.createElement(tag);
      if (text !== undefined) n.textContent = String(text);
      if (cls) n.className = cls;
      return n;
    };
  const svg = (tag, attrs, text) => {
    const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    if (text !== undefined) n.textContent = text;
    return n;
  };
  /* Print a formula given in the tool's ASCII syntax the way a paper sets it:
     EF(p36 & ~K[A](p36)) becomes EF(p36 ∧ ¬K_A p36) with real subscripts.
     Presentation only; requests always carry the ASCII text, kept as the tooltip. */
  function math(ascii) {
    const out = node('span', undefined, 'math');
    out.setAttribute('role', 'math');
    out.setAttribute('aria-label', ascii);
    out.title = ascii;
    const ops = { '&': '∧', '|': '∨', '->': '→', '<->': '↔' };
    const tokens = String(ascii).match(/<->|->|[A-Z]+\[[^\]]*\]|[A-Za-z_]+\d*|\d+|\S/g) || [];
    tokens.forEach((t, i) => {
      const modal = /^([A-Z]+)\[([^\]]*)\]$/.exec(t),
        atom = /^([a-z])(\d+)$/.exec(t);
      if (ops[t]) out.append(node('span', ops[t], 'op'));
      else if (t === '~' || t === '!') out.append(node('span', '¬', 'neg'));
      else if (t === '(' || t === ')') {
        // K[A](p) is printed K_A p: drop the brackets around a single atom after a modality.
        const lone =
          (t === '(' && /\]$/.test(tokens[i - 1] || '') && tokens[i + 2] === ')') ||
          (t === ')' && tokens[i - 2] === '(' && /\]$/.test(tokens[i - 3] || ''));
        if (!lone) out.append(node('span', t, 'paren'));
      } else if (modal) {
        const m = node('span', modal[1], 'modal'),
          agents = modal[2].split(',').map((a) => a.trim()),
          group = node('sub', agents.length > 1 ? '{' : '');
        agents.forEach((a, j) => group.append(j ? ',' : '', node('var', a)));
        if (agents.length > 1) group.append('}');
        m.append(group);
        out.append(m);
      } else if (atom) out.append(node('var', atom[1]), node('sub', atom[2]));
      else if (/^[A-Z]+$/.test(t)) out.append(node('span', t, 'modal'));
      else out.append(t);
    });
    return out;
  }
  function caption(label, text, tag = 'p') {
    const c = node(tag, undefined, tag === 'p' ? 'caption' : undefined);
    c.append(node('b', label + '.'), ' ');
    // $x$ marks a variable, set in italics like the formulas it refers to.
    text.split(/\$([^$]+)\$/).forEach((part, i) => c.append(i % 2 ? node('var', part) : part));
    return c;
  }
  /* A figure saved for slides or a paper. The stylesheet does not travel with the file,
     so every element takes the paint and type it is drawn with on this page; the legend,
     which the page sets beside the drawing, is drawn into the file. */
  const PAINT = [
      'fill',
      'fill-opacity',
      'stroke',
      'stroke-width',
      'stroke-dasharray',
      'stroke-linejoin',
    ],
    TYPE = ['font-family', 'font-size', 'font-style', 'font-weight', 'text-anchor'];
  function standalone(drawing, legend) {
    const copy = drawing.cloneNode(true),
      shown = [...drawing.querySelectorAll('*')],
      kept = [...copy.querySelectorAll('*')],
      selection = copy.querySelector('.selection');
    shown.forEach((e, i) => {
      const k = kept[i],
        style = getComputedStyle(e),
        text = e.tagName === 'text' || e.tagName === 'tspan';
      if (e.tagName !== 'g' && e.tagName !== 'title')
        for (const a of text ? [...PAINT, ...TYPE] : PAINT)
          k.setAttribute(a, style.getPropertyValue(a));
      for (const a of ['class', 'data-cell']) k.removeAttribute(a);
    });
    selection?.remove(); // the outline of the cell chosen on the page is not part of the figure
    let [, , w, h] = copy.getAttribute('viewBox').split(' ').map(Number);
    if (legend) {
      const pen = document.createElement('canvas').getContext('2d'),
        family = getComputedStyle(legend).fontFamily;
      pen.font = '11px ' + family;
      let x = 43;
      for (const item of legend.children) {
        const mark = getComputedStyle(item, '::before');
        copy.append(
          svg('rect', {
            x,
            y: h + 5,
            width: 9,
            height: 9,
            fill: mark.backgroundColor,
            stroke: mark.borderTopColor,
            'stroke-width': 0.8,
          }),
          svg(
            'text',
            { x: x + 14, y: h + 13.5, 'font-family': family, 'font-size': 11, fill: '#000' },
            item.textContent,
          ),
        );
        x += 14 + pen.measureText(item.textContent).width + 18;
      }
      h += 24;
    }
    copy.setAttribute('viewBox', `0 0 ${w} ${h}`);
    copy.setAttribute('width', w);
    copy.setAttribute('height', h);
    copy.removeAttribute('class');
    const version = document.querySelector('meta[name="timesec-version"]')?.content || '';
    copy.prepend(
      svg(
        'desc',
        {},
        `Drawn by TimeSec-K ${version} (guided demonstration) from a verification run, ` +
          new Date().toISOString() +
          '.',
      ),
      svg('rect', { width: w, height: h, fill: '#fff' }),
    );
    return (
      '<?xml version="1.0" encoding="UTF-8"?>\n' +
      new XMLSerializer().serializeToString(copy) +
      '\n'
    );
  }
  function saveFigure(drawing, file, legend) {
    const b = node('button', 'Save figure as SVG', 'save-figure');
    b.type = 'button';
    b.onclick = () => {
      const a = node('a');
      a.href = URL.createObjectURL(
        new Blob([standalone(drawing, legend)], { type: 'image/svg+xml' }),
      );
      a.download = file;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
    return b;
  }
  const labels = [
    'Nonce #1 accepted in session 3',
    'Normal completion (session 3)',
    'Nonce #1 received in session 3',
    'Nonce #1 rejected by content check in session 3',
  ];
  const queryLabels = {
    q1: 'Both foreign nonces rejected for age',
    q2: 'Counterexample to A’s knowledge in session 2',
    q3: 'First wrong acceptance + second foreign age rejection',
  };
  const proof = { prepared: {}, runs: {}, points: [] };
  let busy = false,
    timing = null,
    cellChoice = null;
  async function post(path, payload) {
    const r = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (!r.ok) throw Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  function status(k, msg, failed = false) {
    const n = $('status' + k);
    n.textContent = msg;
    n.classList.toggle('failed', failed);
  }
  function setBusy(x) {
    busy = x;
    document.querySelectorAll('.run').forEach((n) => (n.disabled = x));
    $('exportDemo').disabled = x || !Object.keys(proof.runs).length;
    for (const id of ['pointD', 'pointF']) $(id).disabled = x;
  }
  async function action(k, fn) {
    if (busy) return;
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      /* fetch() rejects with a TypeError when the local service does not answer */
      status(
        k,
        'No verdict: ' +
          (e instanceof TypeError
            ? 'the local service is not answering. Start it again (make demo) and reload this page.'
            : e.message),
        true,
      );
    } finally {
      setBusy(false);
    }
  }
  function clear(k) {
    const n = $('result' + k);
    n.replaceChildren();
    n.hidden = true;
    return n;
  }
  function show(k) {
    const n = $('result' + k);
    n.hidden = false;
    return n;
  }
  function tag(s) {
    return node(
      'span',
      String(s || 'unknown').toUpperCase(),
      'tag ' + String(s || 'unknown').toLowerCase(),
    );
  }
  function metric(n, label) {
    const d = node('div', undefined, 'metric');
    d.append(node('b', n), node('span', label));
    return d;
  }
  function metrics(items) {
    const d = node('div', undefined, 'metrics');
    for (const [v, k] of items) d.append(metric(v, k));
    return d;
  }
  function table(head, rows) {
    const wrap = node('div', undefined, 'table-wrap'),
      t = node('table'),
      h = node('thead'),
      hr = node('tr'),
      b = node('tbody');
    head.forEach((v) => hr.append(node('th', v)));
    h.append(hr);
    t.append(h, b);
    for (const row of rows) {
      const tr = node('tr');
      for (const v of row) {
        const td = node('td');
        td.append(v instanceof Node ? v : node('span', v));
        tr.append(td);
      }
      b.append(tr);
    }
    wrap.append(t);
    return wrap;
  }
  function detail(title, body) {
    const d = node('details');
    d.append(node('summary', title), body);
    return d;
  }
  function workbench(m) {
    const a = node('a', 'Inspect the compiled model in the Workbench', 'link');
    a.href = '/?model=' + encodeURIComponent(m.model) + '&view=dbm';
    return a;
  }
  function hash(m, which = 'Model') {
    return node('p', which + ' SHA-256: ' + m.sha256['model.nta'], 'hash');
  }
  async function prepare(k, stage) {
    status(stage, 'Preparing and independently validating ' + k + ' model…');
    const m = await post('/api/demo-prepare', { case: k });
    if (m.status !== 'validated' || m.case !== k || !m.sha256?.['model.nta'])
      throw Error('Fixture not validated');
    proof.prepared[k] = m;
    return m;
  }
  function spec(m) {
    return { model: m.model, scenario: m.scenario };
  }
  function save(key, path, request, response) {
    proof.runs[key] = { path, request, response };
  }
  function verdictHeader(title, s, seconds) {
    const h = node('div', undefined, 'result-head');
    h.append(node('h3', title), tag(s));
    if (typeof seconds === 'number')
      h.append(node('span', 'computed live in ' + seconds.toFixed(2) + ' s', 'muted'));
    return h;
  }
  function trace(w, label) {
    if (!w?.audit) return null;
    const a = w.audit;
    const wrap = node('div');
    wrap.append(node('p', 'Audit: ' + a.status + '; exact cut ' + w.native_cut_depth));
    wrap.append(
      table(
        ['Time', 'Session / step', 'Action', 'Message / outcome'],
        (a.events || []).map((e) => [
          e.elapsed ?? '—',
          `${e.session ?? '—'} / ${e.step ?? '—'}`,
          e.phase ?? e.label,
          [e.message, e.outcome].filter(Boolean).join('; '),
        ]),
      ),
    );
    return detail(label, wrap);
  }
  function fail(r, k, n) {
    n.append(
      verdictHeader('Analysis not completed', r.status || 'unknown'),
      node('p', r.error || 'No decisive result. Inspect the exported response.'),
    );
    status(k, 'No conclusive result.', true);
  }
  $('runReplay').onclick = () =>
    action('Replay', async () => {
      const n = clear('Replay');
      delete proof.runs.replay;
      const a = await prepare('shape', 'Replay'),
        b = await prepare('nonce', 'Replay');
      const req = {
        baseline: spec(a),
        candidate: spec(b),
        queries: ['EF(p36)', 'EF(p26)', 'EF(p29)', 'EF(p37)'],
        depth_mode: 'all',
        depth: null,
        trace: true,
        max_zones: 20000,
      };
      status('Replay', 'Exploring both finite models and checking semantic atom correspondence…');
      const r = await post('/api/compare', req);
      save('replay', '/api/compare', req, r);
      show('Replay');
      if (!r.rows) {
        fail(r, 'Replay', n);
        return;
      }
      n.append(verdictHeader('Policy comparison', r.status, r.elapsed_s));
      n.append(
        caption(
          'Table 1',
          'Verdicts of four reachability queries under the two receiver policies. The formula is shown once when both models use the same atom.',
        ),
      );
      n.append(
        table(
          ['Property', 'Shape only', 'Session nonce'],
          r.rows.map((v, i) => {
            const label = node('div'),
              formula = node('small');
            formula.append(math(v.baseline.formula));
            if (!v.candidate.formula) formula.append(' (unmapped in the candidate)');
            else if (v.candidate.formula !== v.baseline.formula)
              formula.append(' ↦ ', math(v.candidate.formula));
            label.append(node('strong', labels[i]), formula);
            return [label, tag(v.baseline.status), tag(v.candidate.status)];
          }),
        ),
      );
      const m = r.models;
      n.append(
        metrics([
          [m.baseline.worlds ?? '—', 'reachable worlds, shape check'],
          [m.candidate.worlds ?? '—', 'reachable worlds, nonce check'],
          [r.rows.filter((v) => v.comparison !== 'not_comparable').length, 'comparable queries'],
        ]),
      );
      const states = r.rows.map((x) => [x.baseline.status, x.candidate.status]);
      if (
        JSON.stringify(states) ===
        JSON.stringify([
          ['sat', 'unsat'],
          ['sat', 'sat'],
          ['sat', 'sat'],
          ['unsat', 'sat'],
        ])
      )
        n.append(
          node(
            'p',
            'The nonce check blocks the selected wrong acceptance while normal completion remains reachable. Raw receipt still occurs: delivery is not acceptance.',
          ),
        );
      else
        n.append(
          node(
            'p',
            'Review the live results; expected demonstration pattern was not established.',
            'muted',
          ),
        );
      const t = trace(
        r.rows[0]?.baseline?.result?.root_witness,
        'Inspect the exact replay witness',
      );
      if (t) n.append(t);
      n.append(hash(a, 'Baseline model'), hash(b, 'Candidate model'), workbench(a));
      status(
        'Replay',
        r.status === 'complete'
          ? 'Fresh comparison complete.'
          : 'Comparison incomplete; inspect individual outcomes.',
        r.status !== 'complete',
      );
    });
  $('runKnowledge').onclick = () =>
    action('Knowledge', async () => {
      const n = clear('Knowledge');
      delete proof.runs.knowledge;
      const m = await prepare('shape', 'Knowledge');
      const req = {
        ...spec(m),
        formula_text: 'EF(E[A,B](p76) & ~C[A,B](p76))',
        depth_mode: 'all',
        depth: null,
        trace: true,
        max_zones: 20000,
      };
      status('Knowledge', 'Exploring the reachable worlds and epistemic partitions…');
      const r = await post('/api/dbm', req);
      save('knowledge', '/api/dbm', req, r);
      show('Knowledge');
      if (!r.result) {
        fail(r, 'Knowledge', n);
        return;
      }
      const z = r.result;
      n.append(
        verdictHeader('Knowledge-gap query', r.status, r.timings_s?.total),
        metrics([
          [z.satisfying_root_count, 'satisfying roots'],
          [z.world_count, 'reachable worlds'],
          [r.analysis.symbolic_nodes, 'symbolic zones'],
        ]),
      );
      if (r.status === 'sat') {
        const found = node('p');
        found.append(
          'There is a reachable world in which ',
          node('var', 'A'),
          ' and ',
          node('var', 'B'),
          ' each know ',
          node('var', 'p'),
          ', but ',
          node('var', 'p'),
          ' is not common knowledge.',
        );
        n.append(found);
      }
      for (const p of z.epistemic_counterexamples || []) {
        const figure = node('figure'),
          chain = kripke(p);
        figure.append(
          chain,
          caption(
            'Figure 1',
            'A chain of worlds that refutes common knowledge of $p$ at the root world. An edge joins two worlds in which the labelled agent has the same local state; edges are not execution steps. The last world falsifies $p$.',
            'figcaption',
          ),
          saveFigure(chain, 'timesec-k-knowledge-chain.svg'),
        );
        n.append(
          node('h3', 'Why common knowledge fails'),
          figure,
          caption(
            'Table 2',
            'Local states in the worlds of Figure 1. Shaded entries are the equal states behind each edge.',
          ),
          localStates(p),
        );
        // Explain this direction only for a two-link A/B counterexample.
        const [root, middle, last] = p.worlds;
        if (
          p.worlds.length === 3 &&
          p.equal_observers[0]?.includes('A') &&
          p.equal_observers[1]?.includes('B') &&
          root.child_holds &&
          middle.child_holds &&
          !last.child_holds
        ) {
          const message = node('p');
          message.append(
            'At ',
            math('w' + root.id),
            ', A cannot rule out ',
            math('w' + middle.id),
            '. There B cannot rule out ',
            math('w' + last.id),
            ', where ',
            node('var', 'p'),
            ' is false. So A does not know that B knows ',
            node('var', 'p'),
            '.',
          );
          n.append(message);
        }
        const t = trace(p.falsifying_witness, 'Inspect the falsifying world’s execution');
        if (t) n.append(t);
      }
      const t = trace(z.root_witness, 'Inspect the root world’s execution');
      if (t) n.append(t);
      n.append(hash(m), workbench(m));
      status('Knowledge', 'Fresh symbolic verification complete.');
    });
  /* Worlds are circles, the root has an incoming arrow, an edge labelled ∼ with an agent
     joins worlds that the agent cannot tell apart. */
  function kripke(p) {
    const r = 38,
      gap = 240,
      cx = (i) => 112 + i * gap,
      cy = 58,
      width = cx(p.worlds.length - 1) + 72;
    const g = svg('svg', {
      viewBox: `0 0 ${width} 142`,
      class: 'kripke',
      role: 'img',
      'aria-label':
        'Worlds ' +
        p.worlds.map((w) => w.id).join(', ') +
        ' joined by equal local observations; the last one falsifies p',
    });
    g.append(
      svg('path', { d: `M28 ${cy} H${cx(0) - r - 9}`, class: 'root-arrow' }),
      svg('path', {
        d: `M${cx(0) - r - 1} ${cy} l-11 -5 v10 z`,
        class: 'arrow-head',
      }),
    );
    p.worlds.forEach((w, i) => {
      if (i) {
        const e = svg('g', { class: 'edge' }),
          mid = (cx(i - 1) + cx(i)) / 2,
          label = svg('text', { x: mid, y: cy - 9, 'text-anchor': 'middle', 'font-size': 27 }, '∼');
        label.append(
          svg(
            'tspan',
            { class: 'var', dy: 6, 'font-size': 16 },
            p.equal_observers[i - 1].join(', '),
          ),
        );
        e.append(
          svg('line', { x1: cx(i - 1) + r, y1: cy, x2: cx(i) - r, y2: cy }),
          label,
          svg('title', {}, 'Equal local state for ' + p.equal_observers[i - 1].join(', ')),
        );
        g.append(e);
      }
      const c = svg('g', { class: 'world' + (w.child_holds ? '' : ' false') }),
        name = svg('text', { x: cx(i), y: cy + 6, 'text-anchor': 'middle', 'font-size': 23 }),
        valuation = svg('text', {
          x: cx(i),
          y: cy + r + 30,
          'text-anchor': 'middle',
          'font-size': 21,
          class: 'valuation',
        });
      name.append(
        svg('tspan', { class: 'var' }, 'w'),
        svg('tspan', { dy: 6, 'font-size': 15 }, w.id),
      );
      valuation.append(w.child_holds ? '' : '¬', svg('tspan', { class: 'var' }, 'p'));
      c.append(
        svg('circle', { cx: cx(i), cy, r }),
        name,
        valuation,
        svg('title', {}, 'World ' + w.id + ': p is ' + (w.child_holds ? 'true' : 'false')),
      );
      g.append(c);
    });
    return g;
  }
  function localStates(p) {
    const agents = Object.keys(p.worlds[0]?.observations || {});
    const t = table(
      ['World', 'p', ...agents.map((a) => 'State of ' + a)],
      p.worlds.map((w, i) => [
        math('w' + w.id),
        (w.child_holds ? 'true' : 'false') +
          (i === 0 ? ' (root)' : i === p.worlds.length - 1 ? ' (falsifying alternative)' : ''),
        ...agents.map((a) => math('s' + w.observations[a])),
      ]),
    );
    t.classList.add('compact');
    t.querySelector('thead th:nth-child(2)').replaceChildren(node('var', 'p'));
    const rows = t.querySelectorAll('tbody tr');
    p.equal_observers.forEach((observers, i) =>
      observers.forEach((a) => {
        const col = agents.indexOf(a) + 2;
        if (col > 1)
          for (const row of [rows[i], rows[i + 1]]) row.children[col].classList.add('shared');
      }),
    );
    return t;
  }
  function val(s) {
    const a = String(s).split('/').map(Number);
    return a[0] / (a[1] ?? 1);
  }
  function queryRows(c) {
    return c.queries.map((q) => {
      const label = node('div');
      const formula = node('small');
      formula.append(math(q.formula));
      label.append(node('strong', queryLabels[q.name] || q.name), formula);
      return [label, tag(q.status), q.satisfying_roots ?? '—'];
    });
  }
  function map(n, r) {
    const wrap = node('div', undefined, 'map-layout'),
      left = node('figure'),
      right = node('div', undefined, 'cell-info');
    const g = svg('svg', {
      viewBox: '0 0 360 328',
      class: 'map',
      role: 'img',
      'aria-label':
        'Exact two-dimensional parameter partition; select a cell using the adjacent menu',
    });
    const x = (v) => 43 + val(v) * 52,
      y = (v) => 279 - val(v) * 52;
    for (let i = 0; i <= 5; i++) {
      g.append(
        svg('path', { d: `M${x(i)} 19 V279 M43 ${y(i)} H303`, class: 'grid' }),
        svg('path', { d: `M${x(i)} 279 v4 M43 ${y(i)} h-4`, class: 'frame' }),
        svg('text', { x: x(i), y: 296, 'text-anchor': 'middle', 'font-size': 11 }, i),
        svg('text', { x: 35, y: y(i) + 3.5, 'text-anchor': 'end', 'font-size': 11 }, i),
      );
    }
    const xTitle = svg(
        'text',
        { x: 173, y: 318, 'text-anchor': 'middle', 'font-size': 12.5 },
        'deadline ',
      ),
      yTitle = svg(
        'text',
        {
          x: 13,
          y: 149,
          transform: 'rotate(-90 13 149)',
          'text-anchor': 'middle',
          'font-size': 12.5,
        },
        'maximum age ',
      );
    xTitle.append(svg('tspan', { class: 'var', 'font-size': 14 }, 'd'));
    yTitle.append(svg('tspan', { class: 'var', 'font-size': 14 }, 'f'));
    g.append(xTitle, yTitle);
    const frame = svg('rect', { x: 43, y: 19, width: 260, height: 260, class: 'frame' });
    const select = node('select');
    select.id = 'demoCell';
    select.setAttribute('aria-label', 'Exact cell');
    const info = node('div');
    const nodes = new Map();
    const selection = svg('g', { class: 'selection' });
    const cells = [...r.cells].sort(
      (a, b) => b.dimension - a.dimension || a.id.localeCompare(b.id),
    );
    function choose(c) {
      cellChoice = c;
      select.value = c.id;
      nodes.forEach((v, k) => v.classList.toggle('selected', k === c.id));
      const chosen = nodes.get(c.id),
        outline = svg(chosen.tagName, {});
      for (const a of ['points', 'cx', 'cy'])
        if (chosen.hasAttribute(a)) outline.setAttribute(a, chosen.getAttribute(a));
      if (chosen.tagName === 'circle') outline.setAttribute('r', 6.5);
      selection.replaceChildren(outline);
      const verdict = { meets: 'met', unknown: 'unknown' }[c.goals.target] || 'not met',
        point = node('p');
      point.append(
        'Representative point (',
        node('var', 'd'),
        ', ',
        node('var', 'f'),
        ') = (' + c.representative.join(', ') + ')',
      );
      info.replaceChildren(
        node('p', `${c.id}, dimension ${c.dimension}`),
        point,
        node('p', 'Both required properties: ' + verdict),
        table(['Query', 'Result', 'Roots'], queryRows(c)),
      );
      $('pointD').value = c.representative[0];
      $('pointF').value = c.representative[1];
      clear('Point');
      status('Point', 'Representative selected. Evaluate to obtain a fresh point witness.');
    }
    for (const c of cells) {
      const points = c.closure_vertices.map((v) => [x(v[0]), y(v[1])]);
      // Fill and stroke come from the stylesheet, keyed on the goal class.
      let shape;
      if (c.dimension === 2)
        shape = svg('polygon', { points: points.map((p) => p.join(',')).join(' ') });
      else if (c.dimension === 1)
        shape = svg('polyline', { points: points.map((p) => p.join(',')).join(' ') });
      else shape = svg('circle', { cx: points[0][0], cy: points[0][1], r: 3.3 });
      shape.classList.add('cell', String(c.goals.target).replace(/[^a-z_-]/gi, ''));
      shape.dataset.cell = c.id;
      shape.append(svg('title', {}, c.id + ': ' + c.goals.target));
      shape.onclick = () => {
        if (!busy) choose(c);
      };
      g.append(shape);
      nodes.set(c.id, shape);
      const o = node('option', `${c.id}, dimension ${c.dimension}, ${c.goals.target}`);
      o.value = c.id;
      select.append(o);
    }
    g.insertBefore(frame, g.querySelector('.cell'));
    g.append(selection);
    const legend = node('div', undefined, 'legend');
    legend.append(
      node('span', 'meets both', 'yes'),
      node('span', 'does not meet both'),
      node('span', 'unknown', 'unknown'),
    );
    left.append(
      g,
      legend,
      caption(
        'Figure 2',
        `Exact partition of the parameter box into ${r.cells.length} cells, with open regions, boundary segments and vertices classified separately. The drawing is approximate; use exact point inspection for a verdict.`,
        'figcaption',
      ),
      saveFigure(g, 'timesec-k-timing-regions.svg', legend),
    );
    right.append(node('h3', 'Select an exact cell'), select, info);
    select.onchange = () => {
      if (!busy) choose(r.cells.find((c) => c.id === select.value));
    };
    wrap.append(left, right);
    n.append(wrap);
    choose(r.cells.find((c) => c.goals.target === 'meets' && c.dimension === 2) || r.cells[0]);
  }
  $('runTiming').onclick = () =>
    action('Timing', async () => {
      const n = clear('Timing');
      clear('Point');
      timing = null;
      delete proof.runs.timing;
      proof.points = [];
      $('pointPanel').hidden = true;
      const m = await prepare('timing', 'Timing');
      const req = {
        ...spec(m),
        assignments: { deadline: { '2:2': 'd' }, max_age: { '2:2': 'f' } },
        box: { d: 5, f: 5 },
        queries: { q1: 'EF(p34 & p36)', q2: 'EF(p36 & ~K[A](p36))', q3: 'EF(p20 & p36)' },
        goals: { target: { q1: 'sat', q2: 'unsat' } },
        depth_mode: 'all',
        depth: null,
        trace: true,
        max_prefixes: 250000,
        max_cells: 1000,
      };
      status('Timing', 'Computing exact affine cells, including all lower-dimensional boundaries…');
      const r = await post('/api/affine', req);
      save('timing', '/api/affine', req, r);
      show('Timing');
      if (r.status !== 'complete' || !r.cells?.length) {
        fail(r, 'Timing', n);
        return;
      }
      timing = { req, r, m };
      n.append(
        verdictHeader('Exact parameter partition', r.status, r.elapsed_s),
        metrics([
          [r.cells.length, 'exact cells'],
          [r.goals.target.meets.length, 'meet both goals'],
          [r.goals.target.unknown.length, 'unknown cells'],
        ]),
      );
      const feasible = r.cells.filter((c) =>
        c.queries.some((q) => q.name === 'q1' && q.status === 'sat'),
      );
      const uncertain = feasible.filter((c) =>
        c.queries.some((q) => q.name === 'q2' && q.status === 'sat'),
      );
      n.append(
        node(
          'p',
          `${feasible.length} cells allow both rejections in one execution. In ${uncertain.length} of these, A can fail to recognise that the rejected nonce in session 2 was foreign. ${r.goals.target.meets.length} cells meet both requirements. These counts include edges and vertices.`,
          'timing-summary',
        ),
      );
      $('pointPanel').hidden = false;
      map(n, r);
      n.append(hash(m), workbench(m));
      status('Timing', 'Fresh synthesis complete. Select a cell or evaluate an exact point.');
    });
  async function point() {
    if (!timing) return;
    await action('Point', async () => {
      const n = clear('Point');
      const { req, r } = timing;
      const q = {
        ...req,
        point: [$('pointD').value.trim(), $('pointF').value.trim()],
        expected_baseline: r.baseline,
      };
      status('Point', 'Computing exact point and witness…');
      const a = await post('/api/affine', q);
      proof.points.push({ path: '/api/affine', request: q, response: a });
      show('Point');
      if (a.status !== 'complete') {
        fail(a, 'Point', n);
        return;
      }
      n.append(
        verdictHeader('Exact point (' + a.point.join(', ') + ')', a.status, a.elapsed_s),
        node(
          'p',
          `The point lies in ${a.cell.id} (dimension ${a.cell.dimension}); representative agreement: ${a.representative_agreement}.`,
        ),
        table(['Property', 'Verdict', 'Satisfying roots'], queryRows(a.result)),
      );
      const outcome = Object.fromEntries(a.result.queries.map((q) => [q.name, q.status]));
      let explanation = 'The calculation left the joint goal undecided.';
      if (outcome.q1 === 'unsat') {
        explanation = 'No execution contains both age rejections. The first requirement fails.';
      } else if (outcome.q2 === 'sat') {
        explanation =
          'A can reject the foreign nonce for age in session 2 without knowing it was foreign. The knowledge requirement fails.';
      } else if (outcome.q1 === 'sat' && outcome.q2 === 'unsat') {
        explanation =
          'Both requirements hold. Both rejections can occur together, and A recognises every foreign age rejection in session 2.';
      }
      n.append(node('p', explanation, 'point-explanation'));
      for (const v of a.result.queries) {
        if (v.witness) {
          const w = v.witness,
            b = node('div');
          b.append(
            node('p', 'Audit: ' + w.audit + '; ' + w.scope),
            node('p', 'Action labels: ' + w.actions.join(', ')),
            node('p', 'Exact delays: ' + w.delays.join(', ')),
          );
          n.append(detail('Exact witness: ' + (queryLabels[v.name] || v.name), b));
        }
      }
      status('Point', 'Fresh point evaluation complete.');
    });
  }
  $('pointForm').onsubmit = (e) => {
    e.preventDefault();
    point();
  };
  for (const [id, limit] of Object.entries({
    pointUncertain: '7/5',
    pointEqual: '3/2',
    pointBelow: '12/5',
    pointBoundary: '5/2',
  })) {
    $(id).onclick = () => {
      if (busy) return;
      $('pointD').value = '3/2';
      $('pointF').value = limit;
      point();
    };
  }
  for (const id of ['pointD', 'pointF'])
    $(id).oninput = () => {
      clear('Point');
      status('Point', 'Coordinates changed. Evaluate again.');
    };
  $('exportDemo').onclick = () => {
    const url = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            {
              format: 'timesec-aamas-guided-demo-v1',
              tool_version: document.querySelector('meta[name="timesec-version"]')?.content || null,
              exported_at: new Date().toISOString(),
              ...proof,
            },
            null,
            2,
          ) + '\n',
        ],
        { type: 'application/json' },
      ),
    );
    const a = node('a');
    a.href = url;
    a.download = 'timesec-aamas-live-evidence.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
})();
