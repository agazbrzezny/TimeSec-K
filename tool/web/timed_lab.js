'use strict';
const $ = (id) => document.getElementById(id);
let busy = false,
  evidence = {},
  nd = null,
  nta = null,
  currentPreset = 'timing';
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function add(parent, ...nodes) {
  parent.append(...nodes);
  return parent;
}
function clear(n) {
  n.replaceChildren();
  return n;
}
function status(id, text, error = false) {
  const n = $(id);
  n.textContent = text;
  n.classList.toggle('failed', error);
}
function setBusy(x) {
  busy = x;
  for (const id of [
    'load',
    'vocab',
    'verify',
    'synthesize',
    'inspect',
    'preset',
    'file',
    'source',
    'config',
    'formula',
    'cut',
    'generate',
    'genSessions',
    'genActive',
    'genPolicy',
    'genDeadline',
    'genAge',
    'applySteps',
    'saveSource',
    'compileNta',
    'compareNative',
    'ntaMode',
    'nativePoint',
    'nativePointQuery',
    'nativePointCut',
    'reclassifyCut',
  ])
    $(id).disabled = x;
  for (const e of $('coordinates').querySelectorAll('input')) e.disabled = x;
  for (const e of $('stepEditor').querySelectorAll('input,select')) e.disabled = x;
  if (!x && $('preset').value === 'custom') $('load').disabled = true;
  updateEditorAvailability();
}
async function request(path, body) {
  const r = await fetch(
    path,
    body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : {},
  );
  const d = await r.json();
  if (!r.ok || d.status === 'unknown') throw Error(d.error || 'No verdict');
  return d;
}
function source() {
  if (!committedSource || rawDirty) throw Error('Validate source first');
  return clone(committedSource);
}
function config() {
  const text = $('config').value.trim();
  if (!text) throw Error('This source has no synthesis configuration');
  try {
    return JSON.parse(text);
  } catch (e) {
    throw Error('The synthesis configuration is not valid JSON: ' + e.message);
  }
}
function refreshExport() {
  $('export').disabled = !Object.keys(evidence).length;
}
function table(headers, rows) {
  const t = el('table'),
    h = el('thead'),
    hr = el('tr');
  headers.forEach((x) => hr.append(el('th', x)));
  h.append(hr);
  t.append(h);
  const b = el('tbody');
  rows.forEach((row) => {
    const tr = el('tr');
    row.forEach((x) =>
      tr.append(add(el('td'), x instanceof Node ? x : document.createTextNode(String(x)))),
    );
    b.append(tr);
  });
  t.append(b);
  return add(el('div', undefined, 'table-wrap'), t);
}
function tag(s) {
  return el('span', s.toUpperCase(), 'tag ' + s);
}
function metrics(rows) {
  const n = el('div', undefined, 'metrics');
  for (const [v, k] of rows)
    n.append(add(el('div', undefined, 'metric'), el('b', String(v)), el('span', k)));
  return n;
}
// A source-level sequence designer. The committed source and draft are distinct.
let graphDraft = null,
  graphRows = [],
  graphStep = 1,
  graphSid = 1,
  editorDirty = false,
  rawDirty = false,
  committedSource = null,
  committedMeta = null;
const clone = (x) => JSON.parse(JSON.stringify(x));
const slotMaps = [
  'extra_generation',
  'timed_generation',
  'delivery_choices',
  'receiver_checks',
  'receiver_deadlines',
  'received_term_max_age',
  'receiver_timing_observations',
  'receiver_bindings',
  'binding_ends',
];
const words = (s) =>
  s
    .split(/[\s,;]+/)
    .map((x) => x.trim())
    .filter(Boolean);
const lines = (s) =>
  s
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean);
function graphPolicy() {
  return graphDraft.key_policy;
}
function graphSlot() {
  return graphSid + ':' + graphStep;
}
function graphSource() {
  const s = clone(graphDraft);
  if (graphRows.some((r) => /[\r\n]/.test(r.term)))
    throw Error('Each message must be one line; use the symbolic term grammar.');
  s.ab = graphRows
    .map((r, i) => `${i + 1}. ${r.sender} -> ${r.receiver} : ${r.term.trim()}`)
    .join('\n');
  return s;
}
function setSlotValue(p, field, key, value) {
  if (value === undefined) {
    if (p[field]) {
      delete p[field][key];
      if (
        !Object.keys(p[field]).length &&
        !['extra_generation', 'timed_generation', 'delivery_choices'].includes(field)
      )
        delete p[field];
    }
  } else {
    (p[field] ??= {})[key] = value;
  }
}
function setBackend(meta) {
  const n = $('backendScope');
  const m = meta?.backend;
  let msg = 'Source DBM: not validated.';
  let unsupported = false;
  if (m) {
    msg =
      'Last validated source · DBM: structure validated (not a security verdict). Legacy NTA / C++ BMC: ';
    unsupported = m.legacy_nta === 'unsupported';
    msg += unsupported
      ? 'translation unavailable — ' + m.reasons.join(', ') + '.'
      : 'translation not checked for this source.';
  }
  if (m)
    msg +=
      ' · Guarded NTA bridge: generate separately. Native binary: ' +
      (m.native_available ? 'installed' : 'not installed') +
      '; experimental nested: ' +
      (m.nested_native_available ? 'installed' : 'not installed') +
      '.';
  n.textContent = msg;
  n.classList.toggle('unsupported', unsupported);
}
function updateEditorAvailability() {
  const active = !!graphDraft && !rawDirty;
  for (const id of [
    'graphSession',
    'insertStep',
    'moveUp',
    'moveDown',
    'removeStep',
    'applySteps',
    'discardDraft',
  ])
    $(id).disabled = busy || !active;
  for (const e of $('graphPanel').querySelectorAll('input,textarea,select'))
    e.disabled = busy || !active;
  $('newDraft').disabled = busy || rawDirty;
  $('saveSource').disabled = busy || !committedSource || rawDirty;
  for (const id of [
    'verify',
    'synthesize',
    'inspect',
    'compileNta',
    'compareNative',
    'nativeVariant',
    'nativePoint',
    'reclassifyCut',
  ])
    $(id).disabled = busy || editorDirty || rawDirty || !committedSource;
  $('discardDraft').disabled = busy || !committedSource || !(editorDirty || rawDirty);
  for (const id of ['downloadNta', 'downloadObs', 'downloadNtaMap'])
    $(id).disabled = busy || !nta || editorDirty || rawDirty;
  $('insertStep').disabled =
    busy ||
    !active ||
    graphRows.length >= 6 ||
    graphRows.length >= Math.floor(30 / (graphDraft?.sessions || 1));
  $('removeStep').disabled = busy || !active || graphRows.length <= 1;
  $('moveUp').disabled = busy || !active || graphStep <= 1;
  $('moveDown').disabled = busy || !active || graphStep >= graphRows.length;
  $('applySteps').disabled = busy || !active;
  $('draftState').textContent = rawDirty
    ? 'JSON not validated'
    : editorDirty
      ? 'Unvalidated draft'
      : 'Validated source';
  $('draftState').classList.toggle('dirty', editorDirty || rawDirty);
  $('graphPanel').classList.toggle('source-raw-dirty', rawDirty);
}
function markDraft() {
  editorDirty = true;
  resetAll();
  status(
    'sourceStatus',
    'Unapplied message edits; verification is paused. Apply messages or discard the draft.',
  );
  status('designerNotice', 'Draft only · changes have not been verified.');
  updateEditorAvailability();
}
function graphSvg(tag, attrs = {}, text) {
  const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  if (text !== undefined) n.textContent = text;
  return n;
}
function segmentList(p, m) {
  return Object.keys(p.receiver_bindings || {}).map((slot) => {
    const [sid, start] = slot.split(':').map(Number);
    return { slot, sid, start, end: p.binding_ends?.[slot] ?? m, implicit: !p.binding_ends };
  });
}
function drawGraph() {
  const n = clear($('protocolGraph'));
  if (!graphDraft || !graphRows.length) {
    n.append(el('p', 'Validate or load a source to begin.', 'muted'));
    return;
  }
  const p = graphPolicy(),
    roles = (p.agents || ['A', 'B', 'I']).filter((a) => a !== 'I');
  for (const r of graphRows)
    for (const a of [r.sender, r.receiver]) if (!roles.includes(a)) roles.push(a);
  const xs = Object.fromEntries(
    roles.map((a, i) => [a, roles.length === 1 ? 290 : 93 + (i * 394) / (roles.length - 1)]),
  );
  const W = 580,
    H = 70 + graphRows.length * 75;
  const svg = graphSvg('svg', {
    viewBox: `0 0 ${W} ${H}`,
    role: 'group',
    'aria-label': 'Protocol sequence diagram',
  });
  $('diagramCount').textContent = `${graphRows.length} messages · session ${graphSid}`;
  for (const a of roles) {
    svg.append(
      graphSvg('rect', { x: xs[a] - 27, y: 4, width: 54, height: 28, rx: 5, class: 'graph-role' }),
      graphSvg(
        'text',
        {
          x: xs[a],
          y: 22,
          'text-anchor': 'middle',
          'font-size': 13,
          'font-weight': 650,
          fill: '#000',
        },
        a,
      ),
      graphSvg('line', { x1: xs[a], x2: xs[a], y1: 33, y2: H - 8, class: 'graph-line' }),
    );
  }
  const segments = segmentList(p, graphRows.length).filter((x) => x.sid === graphSid);
  for (const b of segments) {
    if (!Number.isInteger(b.end) || b.end < b.start || b.end > graphRows.length) continue;
    const y = 46 + (b.start - 1) * 75;
    svg.append(
      graphSvg('rect', {
        x: 4,
        y,
        width: 570,
        height: (b.end - b.start + 1) * 75 - 5,
        rx: 5,
        fill: '#f8edcf',
        opacity: 0.66,
      }),
      graphSvg('rect', {
        x: 4,
        y,
        width: 4,
        height: (b.end - b.start + 1) * 75 - 5,
        rx: 2,
        fill: '#ddaa33',
      }),
    );
  }
  for (const [i, r] of graphRows.entries()) {
    const st = i + 1,
      slot = graphSid + ':' + st,
      y = 46 + i * 75,
      from = xs[r.sender],
      to = xs[r.receiver],
      dir = to >= from ? 1 : -1;
    const check = p.receiver_checks?.[slot],
      choice = p.delivery_choices?.[slot],
      b = segments.find((v) => v.start <= st && v.end >= st);
    const g = graphSvg('g', {
      'class': 'step-arrow' + (graphStep === st ? ' selected' : ''),
      role: 'button',
      tabindex: 0,
      'aria-label': `Select message ${st}: ${r.sender} to ${r.receiver}: ${r.term}`,
      'aria-pressed': graphStep === st ? 'true' : 'false',
      'data-step': st,
    });
    g.append(
      graphSvg('title', {}, r.term),
      graphSvg('rect', { x: 9, y: y + 2, width: 562, height: 66, rx: 5, class: 'step-hit' }),
      graphSvg('text', { x: 17, y: y + 18, class: 'graph-index' }, String(st).padStart(2, '0')),
    );
    const color = check ? '#004488' : choice ? '#bb5566' : '#000';
    const center = (from + to) / 2,
      chars = roles.length > 2 ? 35 : 53;
    const display = r.term.length > chars ? r.term.slice(0, chars - 1) + '…' : r.term;
    g.append(
      graphSvg(
        'text',
        { x: center, y: y + 17, 'text-anchor': 'middle', class: 'graph-message' },
        display,
      ),
    );
    if (from === to) {
      g.append(
        graphSvg('path', {
          d: `M${from} ${y + 27} h25 v14 h-25 l7 -5`,
          stroke: color,
          fill: 'none',
          'stroke-width': 1.7,
        }),
      );
    } else {
      g.append(
        graphSvg('line', {
          x1: from,
          x2: to,
          y1: y + 28,
          y2: y + 28,
          stroke: color,
          'stroke-width': 1.7,
        }),
        graphSvg('path', { d: `M${to} ${y + 28} l${-dir * 8} -4 l0 8 Z`, fill: color }),
      );
    }
    const info = [];
    if (check) info.push(check === 'session_nonce' ? 'Nonce check' : 'Shape check');
    if (p.receiver_deadlines?.[slot] !== undefined) info.push('d ≤ ' + p.receiver_deadlines[slot]);
    if (p.received_term_max_age?.[slot] !== undefined)
      info.push('age ≤ ' + p.received_term_max_age[slot]);
    if (choice)
      info.push((choice.drop ? 'drop · ' : '') + (choice.inject?.length || 0) + ' alternative(s)');
    if (b) info.push(st === b.start ? 'bind' : st === b.end ? 'end binding' : 'relay');
    if (p.extra_generation?.[slot]?.length)
      info.push('fresh ' + p.extra_generation[slot].join(', '));
    const detail = info.join('  ·  ');
    g.append(
      graphSvg(
        'text',
        { x: W / 2, y: y + 48, 'text-anchor': 'middle', class: 'graph-meta' },
        detail.length > 90 ? detail.slice(0, 89) + '…' : detail || 'Direct delivery',
      ),
    );
    const pick = () => {
      if (busy || rawDirty) return;
      graphStep = st;
      drawGraph();
      renderInspector();
      updateEditorAvailability();
    };
    g.addEventListener('click', pick);
    g.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        pick();
        $('protocolGraph').querySelector(`[data-step="${st}"]`)?.focus();
      }
    });
    svg.append(g);
  }
  n.append(svg);
}
function field(parent, name, id, value, opts = {}) {
  const label = el('label', name, opts.full ? 'full' : undefined);
  let n;
  if (opts.items) {
    n = el('select');
    for (const [v, t] of opts.items) {
      const o = el('option', t);
      o.value = v;
      n.append(o);
    }
  } else if (opts.area) {
    n = el('textarea');
    n.rows = opts.rows || 2;
    n.spellcheck = false;
  } else {
    n = el('input');
    n.type = opts.type || 'text';
    if (n.type === 'number') {
      n.min = opts.min ?? 0;
      n.max = opts.max ?? 10000;
      n.step = 1;
    }
    if (n.type === 'checkbox') {
      label.className = 'check';
      n.checked = !!value;
      label.textContent = '';
      label.append(n, document.createTextNode(name));
    } else n.spellcheck = false;
  }
  n.id = id;
  n.setAttribute('aria-label', name);
  if (n.type !== 'checkbox') {
    n.value = value ?? '';
    label.append(n);
  }
  parent.append(label);
  return n;
}
function renderInspector() {
  const n = clear($('messageInspector'));
  if (!graphDraft || !graphRows.length) return;
  const r = graphRows[graphStep - 1],
    p = graphPolicy(),
    slot = graphSlot(),
    roles = p.agents.filter((a) => a !== 'I').map((a) => [a, a]);
  n.append(
    el('h3', `Message ${graphStep}`),
    el('p', `Shared message template · session ${graphSid} policy`, 'section-caption'),
  );
  const a = el('div', undefined, 'editor-fields');
  n.append(a);
  const sender = field(a, 'Sender', 'graphSender', r.sender, { items: roles }),
    receiver = field(a, 'Receiver', 'graphReceiver', r.receiver, { items: roles }),
    term = field(a, 'Symbolic message', 'graphTerm', r.term, { full: true, area: true });
  const updateMessage = () => {
    r.sender = sender.value;
    r.receiver = receiver.value;
    r.term = term.value;
    syncTableRow(graphStep);
    markDraft();
    drawGraph();
  };
  for (const e of [sender, receiver, term]) e.oninput = updateMessage;
  const divider = el('div', undefined, 'inspector-divider');
  divider.append(
    el('h4', `Delivery policy · ${slot}`),
    el(
      'p',
      'Set the grounded values for this session. Alternatives use <key,payload> or a public atom; each on a separate line.',
    ),
  );
  n.append(divider);
  const f = el('div', undefined, 'editor-fields');
  n.append(f);
  const g = field(
      f,
      'Fresh terms (comma separated)',
      'slotFresh',
      (p.extra_generation?.[slot] || []).join(', '),
      { full: true },
    ),
    inject = field(
      f,
      'Alternative messages',
      'slotInject',
      (p.delivery_choices?.[slot]?.inject || []).join('\n'),
      { full: true, area: true },
    ),
    drop = field(f, 'Allow drop', 'slotDrop', p.delivery_choices?.[slot]?.drop, {
      type: 'checkbox',
    }),
    rule = field(f, 'Receiver check', 'slotRule', p.receiver_checks?.[slot] || '', {
      items: [
        ['', 'None'],
        ['ciphertext_shape', 'Ciphertext structure'],
        ['session_nonce', 'Expected nonce'],
      ],
    }),
    deadline = field(f, 'Response deadline', 'slotDeadline', p.receiver_deadlines?.[slot], {
      type: 'number',
    }),
    age = field(f, 'Max. received age', 'slotAge', p.received_term_max_age?.[slot], {
      type: 'number',
    }),
    reportD = field(
      f,
      'Observe deadline result',
      'slotReportDeadline',
      p.receiver_timing_observations?.[slot]?.includes('deadline'),
      { type: 'checkbox' },
    ),
    reportA = field(
      f,
      'Observe age result',
      'slotReportAge',
      p.receiver_timing_observations?.[slot]?.includes('received_age'),
      { type: 'checkbox' },
    ),
    bind = field(f, 'Expected bound atom', 'slotBinding', p.receiver_bindings?.[slot] || '', {}),
    end = field(f, 'Binding end step', 'slotEnd', p.binding_ends?.[slot], {
      type: 'number',
      min: graphStep + 1,
      max: graphRows.length,
    });
  end.placeholder = 'Last step (implicit)';
  bind.placeholder = 'e.g. N#1';
  deadline.placeholder = 'No limit';
  age.placeholder = 'No limit';
  const note = el(
    'p',
    'Empty binding atom = no binding. An explicit end enables the source DBM segment syntax. Intermediate relay slots are derived from declared endpoints; validation still checks all messages.',
    'section-caption',
  );
  n.append(note);
  const note2 = el(
    'p',
    p.observe_receiver_decisions
      ? 'Own decision memory: enabled.'
      : 'Own decision memory: disabled.',
    'section-caption',
  );
  n.append(note2);
  const observe = field(
    f,
    'Observe own receiver decisions (all sessions)',
    'policyObserve',
    p.observe_receiver_decisions,
    { type: 'checkbox' },
  );
  const number = (e) =>
    e.validity.badInput
      ? 'INVALID NUMBER'
      : e.value === ''
        ? undefined
        : e.checkValidity()
          ? Number(e.value)
          : e.value;
  const change = () => {
    setSlotValue(p, 'extra_generation', slot, words(g.value).length ? words(g.value) : undefined);
    const candidates = lines(inject.value);
    setSlotValue(
      p,
      'delivery_choices',
      slot,
      drop.checked || candidates.length ? { drop: drop.checked, inject: candidates } : undefined,
    );
    setSlotValue(p, 'receiver_checks', slot, rule.value || undefined);
    setSlotValue(p, 'receiver_deadlines', slot, number(deadline));
    setSlotValue(p, 'received_term_max_age', slot, number(age));
    const reports = [
      ...(reportD.checked ? ['deadline'] : []),
      ...(reportA.checked ? ['received_age'] : []),
    ];
    setSlotValue(p, 'receiver_timing_observations', slot, reports.length ? reports : undefined);
    setSlotValue(p, 'receiver_bindings', slot, bind.value.trim() || undefined);
    if (p.binding_ends || end.value !== '') {
      if (!p.binding_ends)
        p.binding_ends = Object.fromEntries(
          Object.keys(p.receiver_bindings || {}).map((k) => [k, graphRows.length]),
        );
      setSlotValue(
        p,
        'binding_ends',
        slot,
        bind.value.trim() ? (number(end) ?? graphRows.length) : undefined,
      );
      if (p.binding_ends) {
        for (const k of Object.keys(p.binding_ends))
          if (!p.receiver_bindings?.[k]) delete p.binding_ends[k];
        for (const k of Object.keys(p.receiver_bindings || {}))
          if (!(k in p.binding_ends)) p.binding_ends[k] = graphRows.length;
        if (!Object.keys(p.binding_ends).length) delete p.binding_ends;
      }
    }
    const relays = [];
    for (const b of segmentList(p, graphRows.length))
      if (Number.isInteger(b.end) && b.end <= graphRows.length)
        for (let st = b.start + 1; st < b.end; st++) relays.push(`${b.sid}:${st}`);
    if (relays.length) p.binding_relays = relays;
    else delete p.binding_relays;
    if (observe.checked) p.observe_receiver_decisions = true;
    else delete p.observe_receiver_decisions;
    note2.textContent = observe.checked
      ? 'Own decision memory: enabled.'
      : 'Own decision memory: disabled.';
    markDraft();
    drawGraph();
  };
  for (const e of [g, inject, drop, rule, deadline, age, reportD, reportA, bind, end, observe])
    e.oninput = change;
}
function renderInventory() {
  const n = clear($('inventoryEditor'));
  if (!graphDraft) return;
  const p = graphPolicy();
  const vars = field(
      n,
      'Session variables',
      'inventoryVars',
      (graphDraft.session_vars || '').split(';').filter(Boolean).join(', '),
      {},
    ),
    target = field(n, 'Secrecy target (ground atom)', 'inventoryTarget', p.target_term, {}),
    pub = field(n, 'Public terms', 'inventoryPublic', (p.public || []).join(', '), {
      full: true,
      area: true,
    }),
    inv = field(
      n,
      'Inverse key pairs (one pair per line)',
      'inventoryInverses',
      Object.entries(p.inverses || {})
        .filter(([a, b]) => a <= b)
        .map(([a, b]) => `${a} = ${b}`)
        .join('\n'),
      { full: true, area: true, rows: 4 },
    );
  vars.oninput = () => {
    graphDraft.session_vars = words(vars.value).join(';');
    markDraft();
  };
  target.oninput = () => {
    p.target_term = target.value.trim();
    markDraft();
  };
  pub.oninput = () => {
    p.public = words(pub.value);
    markDraft();
  };
  inv.oninput = () => {
    const d = Object.create(null);
    let valid = true;
    for (const l of lines(inv.value)) {
      const m = l.match(
        /^([A-Za-z_][A-Za-z0-9_]*(?:#\d+)?-?)\s*=\s*([A-Za-z_][A-Za-z0-9_]*(?:#\d+)?-?)$/,
      );
      if (!m) {
        valid = false;
        break;
      }
      const [_, a, b] = m;
      if ((a in d && d[a] !== b) || (b in d && d[b] !== a)) {
        valid = false;
        break;
      }
      d[a] = b;
      d[b] = a;
    }
    p.inverses = valid ? d : { 'INVALID KEY PAIR': 'INVALID KEY PAIR' };
    markDraft();
  };
  for (const a of p.agents || []) {
    const e = field(
      n,
      `Initial private inventory · ${a}`,
      `inventory_${a}`,
      (p.initial?.[a] || []).join(', '),
      {},
    );
    e.oninput = () => {
      p.initial[a] = words(e.value);
      markDraft();
    };
  }
}
function syncTableRow(st) {
  const row = $('stepEditor').querySelector(`[data-step="${st}"]`);
  if (!row) return;
  const [sender, receiver] = row.querySelectorAll('select');
  const r = graphRows[st - 1];
  sender.value = r.sender;
  receiver.value = r.receiver;
  row.querySelector('input').value = r.term;
}
function renderTable() {
  const n = clear($('stepEditor'));
  for (const [i, r] of graphRows.entries()) {
    const st = i + 1,
      row = el('div', undefined, 'step-edit-row');
    row.dataset.step = String(st);
    const select = (v, label) => {
      const a = el('select');
      a.setAttribute('aria-label', label + ' step ' + st);
      for (const x of graphPolicy().agents.filter((a) => a !== 'I')) {
        const o = el('option', x);
        o.value = x;
        a.append(o);
      }
      a.value = v;
      return a;
    };
    const term = el('input'),
      sender = select(r.sender, 'Sender'),
      receiver = select(r.receiver, 'Receiver');
    term.value = r.term;
    term.setAttribute('aria-label', 'Message step ' + st);
    term.spellcheck = false;
    row.append(el('span', String(st)), sender, el('span', '→'), receiver, term);
    row.oninput = () => {
      r.sender = sender.value;
      r.receiver = receiver.value;
      r.term = term.value;
      markDraft();
      drawGraph();
      if (graphStep === st) renderInspector();
    };
    n.append(row);
  }
}
function refreshDesigner() {
  const s = clear($('graphSession'));
  if (graphDraft)
    for (let i = 1; i <= (graphDraft.sessions || 1); i++) {
      const o = el('option', 'Session ' + i);
      o.value = i;
      s.append(o);
    }
  s.value = String(graphSid);
  renderTable();
  drawGraph();
  renderInspector();
  renderInventory();
  updateEditorAvailability();
}
function renderSteps(s) {
  graphDraft = clone(s);
  if (typeof graphDraft.key_policy === 'string')
    graphDraft.key_policy = JSON.parse(graphDraft.key_policy);
  graphRows = [];
  graphStep = graphSid = 1;
  for (const raw of s.ab.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || line.startsWith('//')) continue;
    const m = line.match(/^(?:(\d+)\s*[:.)]\s*)?([ABS])\s*->\s*([ABS])\s*:\s*(.+)$/);
    if (!m) {
      graphDraft = null;
      graphRows = [];
      break;
    }
    graphRows.push({ sender: m[2], receiver: m[3], term: m[4] });
  }
  editorDirty = false;
  status('designerNotice', 'Select a message to inspect or edit its policy.');
  refreshDesigner();
}
// Renumber all recognized event references. Do not silently drop declarations or alter a binding interval.
function changeOrder(order, newRow = null) {
  const p = graphPolicy(),
    m = graphRows.length,
    newIndex = new Map(order.map((old, i) => [old, i + 1]));
  const mapSlot = (k) => {
    const [sid, st] = k.split(':').map(Number);
    if (!newIndex.has(st))
      throw Error(`Message ${st} has an explicit declaration (${k}); clear it first.`);
    return `${sid}:${newIndex.get(st)}`;
  };
  for (const b of segmentList(p, m)) {
    if (!Number.isInteger(b.end) || b.end <= b.start || b.end > m)
      throw Error('Fix invalid binding end before changing the schedule.');
    const indices = [];
    for (let i = b.start; i <= b.end; i++) {
      if (!newIndex.has(i))
        throw Error('Remove the binding declaration before removing a segment message.');
      indices.push(newIndex.get(i));
    }
    if (indices.some((v, i) => i > 0 && v !== indices[i - 1] + 1))
      throw Error(
        'A binding segment must remain consecutive and in order. Change its declaration first.',
      );
    if (b.implicit && indices.at(-1) !== order.length)
      throw Error(
        'This binding has an implicit final step. Declare an explicit end before extending the schedule.',
      );
  }
  const next = clone(p);
  for (const f of slotMaps)
    if (p[f])
      next[f] = Object.fromEntries(
        Object.entries(p[f]).map(([k, v]) => [
          mapSlot(k),
          f === 'binding_ends' ? newIndex.get(v) : v,
        ]),
      );
  if (p.binding_relays) next.binding_relays = p.binding_relays.map(mapSlot);
  graphDraft.key_policy = next;
  graphRows = order.map((i) => (i === null ? newRow : graphRows[i - 1]));
}
function structural(action) {
  if (busy || !graphDraft || rawDirty) return;
  try {
    const order = graphRows.map((_, i) => i + 1),
      old = graphStep;
    if (action === 'insert') {
      if (
        graphRows.length >= 6 ||
        graphRows.length + 1 > Math.floor(30 / (graphDraft.sessions || 1))
      )
        throw Error('Source schedule size limit.');
      const r = graphRows[old - 1];
      order.splice(old, 0, null);
      changeOrder(order, { sender: r.receiver, receiver: r.sender, term: r.receiver });
      graphStep = old + 1;
    } else if (action === 'remove') {
      if (order.length <= 1) throw Error('At least one message is required.');
      order.splice(old - 1, 1);
      changeOrder(order);
      graphStep = Math.min(old, graphRows.length);
    } else {
      const j = old - 1 + (action === 'up' ? -1 : 1);
      if (j < 0 || j >= order.length) return;
      [order[old - 1], order[j]] = [order[j], order[old - 1]];
      changeOrder(order);
      graphStep = j + 1;
    }
    markDraft();
    refreshDesigner();
  } catch (e) {
    status('designerNotice', e.message, true);
  }
}
$('graphSession').onchange = () => {
  graphSid = Number($('graphSession').value);
  drawGraph();
  renderInspector();
  updateEditorAvailability();
};
$('insertStep').onclick = () => structural('insert');
$('removeStep').onclick = () => structural('remove');
$('moveUp').onclick = () => structural('up');
$('moveDown').onclick = () => structural('down');
$('discardDraft').onclick = () => {
  if (!committedSource || busy) return;
  if (rawDirty) {
    rawDirty = false;
    $('source').value = JSON.stringify(committedSource, null, 2);
    $('ab').textContent = committedSource.ab;
    showAtoms(committedMeta.vocabulary);
  }
  renderSteps(committedSource);
  status('sourceStatus', 'Draft discarded; last validated source restored.');
  setBackend(committedMeta);
};
$('newDraft').onclick = () => {
  if (busy || rawDirty) return;
  const starter = {
    name: 'Custom nonce exchange',
    ab: '1. A -> B : {Nonce}KB\n2. B -> A : {Nonce}KA',
    knowledge_mode: 'active',
    sessions: 1,
    session_vars: 'Nonce',
    bound: 10,
    key_policy: {
      agents: ['A', 'B', 'I'],
      public: ['A', 'B', 'I', 'KA', 'KB', 'KI'],
      inverses: { KA: 'KA-', 'KA-': 'KA', KB: 'KB-', 'KB-': 'KB', KI: 'KI-', 'KI-': 'KI' },
      initial: { A: ['KA-'], B: ['KB-'], I: ['KI-'] },
      extra_generation: { '1:1': ['Nonce#1'] },
      timed_generation: {},
      target_term: 'Nonce#1',
      delivery_choices: { '1:1': { drop: true, inject: [] } },
      description: 'Editable one-session nonce exchange; explicitly listed drop alternative.',
    },
  };
  renderSteps(starter);
  markDraft();
  status(
    'designerNotice',
    'New draft from nonce-exchange template. Review its declarations before applying.',
  );
};

function installSource(p, label) {
  rawDirty = false;
  committedSource = clone(p.source);
  committedMeta = p;
  if (currentPreset === 'generated' || currentPreset === 'custom') $('preset').value = 'custom';
  $('source').value = JSON.stringify(p.source, null, 2);
  $('config').value = p.synthesis ? JSON.stringify(p.synthesis, null, 2) : '';
  $('formula').value = p.formula || '';
  $('cut').value = '';
  $('ab').textContent = p.source.ab;
  showAtoms(p.vocabulary);
  renderSteps(p.source);
  setBackend(p);
  resetAll();
  status('sourceStatus', label);
}
$('generate').onclick = () =>
  run('sourceStatus', 'Generating and validating protocol…', async () => {
    const fields = ['genSessions', 'genActive', 'genDeadline', 'genAge'];
    for (const id of fields)
      if (!$(id).value || !$(id).checkValidity()) throw Error('Invalid generator input');
    const p = await request('/api/timed-lab', {
      operation: 'generate',
      sessions: Number($('genSessions').value),
      active: Number($('genActive').value),
      policy: $('genPolicy').value,
      deadline: Number($('genDeadline').value),
      age: Number($('genAge').value),
    });
    currentPreset = 'generated';
    installSource(p, 'Generated source validated.');
  });
$('applySteps').onclick = () =>
  run('sourceStatus', 'Validating edited messages…', async () => {
    if (!graphDraft || rawDirty) throw Error('Validate a source before editing messages');
    const s = graphSource();
    const r = await request('/api/timed-lab', { operation: 'vocabulary', source: s });
    currentPreset = 'custom';
    installSource(
      { source: s, vocabulary: r.vocabulary, backend: r.backend },
      'Messages validated. Enter a formula or synthesis configuration.',
    );
  });
$('saveSource').onclick = () =>
  run('sourceStatus', 'Validating source for export…', async () => {
    const s = source();
    await request('/api/timed-lab', { operation: 'vocabulary', source: s });
    const a = el('a');
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(s, null, 2)], { type: 'application/json' }),
    );
    a.download = 'timesec-source.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    status('sourceStatus', 'Validated source JSON exported.');
  });
function showAtoms(v) {
  clear($('atoms')).append(
    table(
      ['Atom', 'Meaning', 'Query'],
      Object.entries(v).map(([k, x]) => {
        const b = el('button', 'Use EF', 'secondary atom-use');
        b.type = 'button';
        b.onclick = () => {
          if (busy || editorDirty || rawDirty) return;
          $('formula').value = 'EF(p' + k + ')';
          $('formula').dispatchEvent(new Event('input'));
          $('formula').focus();
        };
        return ['p' + k, x, b];
      }),
    ),
  );
}
function clearResult(id) {
  const n = clear($(id));
  n.hidden = true;
}
function resetAll() {
  evidence = {};
  nd = null;
  nta = null;
  status('ntaStatus', 'No NTA generated.');
  for (const id of ['queryResult', 'ndResult', 'pointResult', 'nativePointResult', 'ntaResult'])
    clearResult(id);
  $('pointPanelLab').hidden = true;
  status('queryStatus', 'No verification executed.');
  status('ndStatus', 'No synthesis executed.');
  status('pointStatus', '');
  status('nativePointStatus', '');
  refreshExport();
}
async function run(statusId, working, fn) {
  if (busy) return;
  setBusy(true);
  status(statusId, working);
  try {
    await fn();
  } catch (e) {
    status(statusId, 'UNKNOWN / ' + e.message, true);
  } finally {
    setBusy(false);
  }
}
async function loadPreset() {
  await run('sourceStatus', 'Loading reference source…', async () => {
    const p = await request('/api/timed-lab/preset?name=' + encodeURIComponent($('preset').value));
    currentPreset = $('preset').value;
    installSource(p, 'Reference source validated.');
  });
}
$('load').onclick = loadPreset;
/* Choosing a preset loads it, so the list never names a source that is not the loaded one. */
$('preset').onchange = () => {
  $('load').disabled = busy || $('preset').value === 'custom';
  if ($('preset').value !== 'custom') loadPreset();
};
$('file').onchange = async () => {
  const f = $('file').files[0];
  if (!f) return;
  await run('sourceStatus', 'Validating imported source…', async () => {
    if (f.size > 50000) throw Error('Source file exceeds 50 KB');
    const s = JSON.parse(await f.text());
    const r = await request('/api/timed-lab', { operation: 'vocabulary', source: s });
    currentPreset = 'custom';
    installSource(
      { source: s, vocabulary: r.vocabulary, backend: r.backend },
      'Imported source validated. Enter a formula or a synthesis configuration.',
    );
  });
};
$('vocab').onclick = () =>
  run('sourceStatus', 'Validating source…', async () => {
    const s = JSON.parse($('source').value);
    const r = await request('/api/timed-lab', { operation: 'vocabulary', source: s });
    const changed = rawDirty || JSON.stringify(s) !== JSON.stringify(committedSource);
    if (changed) {
      currentPreset = 'custom';
      installSource(
        { source: s, vocabulary: r.vocabulary, backend: r.backend },
        'Source validated. Choose a formula for the new vocabulary.',
      );
    } else {
      renderSteps(s);
      setBackend(r);
      status('sourceStatus', 'Source validated.');
    }
  });
$('source').oninput = () => {
  rawDirty = true;
  currentPreset = 'custom';
  $('preset').value = 'custom';
  $('load').disabled = true;
  resetAll();
  clear($('atoms'));
  $('ab').textContent = 'Source edited; validate to refresh preview.';
  status('sourceStatus', 'Source edited; validation required.');
  updateEditorAvailability();
};
$('config').oninput = () => {
  nd = null;
  delete evidence.synthesis;
  delete evidence.point;
  clearNativePoint();
  delete evidence.section;
  clearResult('ndResult');
  clearResult('pointResult');
  $('pointPanelLab').hidden = true;
  status('ndStatus', 'Configuration edited; rerun synthesis.');
  refreshExport();
};
$('formula').oninput = $('cut').oninput = () => {
  delete evidence.query;
  delete evidence.native;
  clearResult('queryResult');
  status('queryStatus', 'Query changed; rerun verification.');
  refreshExport();
};
function tree(t) {
  const n = el('div', undefined, 'formula-tree');
  if (t.omitted) return add(n, el('p', 'Explanation omitted (display cap).'));
  const label =
    t.kind === 'modal'
      ? t.operator + '[' + t.group.join(',') + ']'
      : t.kind === 'atom'
        ? t.atom
        : t.kind;
  const p = el('p');
  p.append(
    el('strong', label + ' · W' + t.world + ' · '),
    el('span', t.truth ? 'true' : 'false', t.truth ? 'status-good' : 'status-bad'),
  );
  n.append(p);
  if (t.path)
    n.append(
      el(
        'p',
        'Alternative path: ' +
          t.path.map((x) => 'W' + x).join(' → ') +
          (t.links.length
            ? ' | ' + t.links.map((x) => x.agents.join(',')).join(' / ')
            : ' (reflexive)'),
      ),
    );
  if (t.alternatives_checked !== undefined)
    n.append(
      el(
        'p',
        t.alternatives_checked +
          ' accessible worlds checked; no falsifying alternative. Summary only.',
        'muted',
      ),
    );
  if (t.path_omitted) n.append(el('p', 'Path omitted: ' + t.path_omitted + ' worlds.', 'muted'));
  for (const c of t.children || []) n.append(tree(c));
  return n;
}
function epistemicPaths(w, n) {
  const paths = [];
  function visit(t) {
    if (t.path) paths.push(t);
    for (const c of t.children || []) visit(c);
  }
  visit(w.explanation);
  if (!paths.length) return el('p', 'No falsifying epistemic path in this explanation.', 'muted');
  const panel = el('div', undefined, 'epistemic-paths');
  panel.append(
    el('h3', 'Epistemic counterexample paths'),
    el(
      'p',
      'Each edge is an observed indistinguishability relation; this is a witness subgraph, not the full Kripke frame. Select a world to inspect its execution.',
      'muted',
    ),
  );
  for (const t of paths.slice(0, 16)) {
    const row = el('div', undefined, 'path-card');
    row.append(
      el('p', t.operator + '[' + t.group.join(',') + '] · falsifying alternative', 'path-title'),
    );
    const seq = el('div', undefined, 'world-path');
    t.path.forEach((id, i) => {
      if (i) {
        const e = t.links[i - 1];
        seq.append(
          add(el('div', undefined, 'ep-edge'), el('span', e.agents.join(', ')), el('span', '↔')),
        );
      }
      const world = w.worlds.find((v) => v.id === id);
      const b = el('button', undefined, 'world-node' + (id === w.root ? ' root-node' : ''));
      b.type = 'button';
      b.append(
        el('strong', 'W' + id),
        el(
          'small',
          (world ? world.action_cut + ' actions' : 'world') +
            (i === t.path.length - 1 ? ' · falsifies' : ''),
        ),
      );
      b.onclick = () => {
        const d = [...n.querySelectorAll('.world-detail')].find(
          (x) => x.dataset.world === String(id),
        );
        if (d) {
          d.open = true;
          d.scrollIntoView({ block: 'nearest' });
          d.querySelector('summary').focus();
        }
      };
      seq.append(b);
    });
    row.append(seq);
    panel.append(row);
  }
  if (paths.length > 16)
    panel.append(
      el(
        'p',
        'Only the first 16 paths are drawn; see the explanation tree for all materialized paths.',
        'muted',
      ),
    );
  return panel;
}
function renderWitness(w) {
  const n = el('div');
  n.append(epistemicPaths(w, n), el('h3', 'Epistemic explanation'), tree(w.explanation));
  if (w.truncated)
    n.append(
      el('p', 'Explanation display cap reached. The finite verdict is unchanged.', 'lab-notice'),
    );
  n.append(el('h3', 'Reachable worlds and exact timed executions'));
  for (const v of w.worlds) {
    const d = el('details', undefined, 'world-detail');
    d.open = v.id === w.root;
    d.dataset.world = String(v.id);
    d.append(
      el(
        'summary',
        'W' +
          v.id +
          (v.id === w.root ? ' · root' : ' · alternative') +
          ' · ' +
          v.action_cut +
          ' actions · schedule verified',
      ),
    );
    d.append(el('p', 'True atoms: ' + (v.atoms.join(', ') || 'none')));
    d.append(
      table(
        ['Agent', 'Known terms', 'Private decision / binding memory'],
        Object.entries(v.observations).map(([a, o]) => [
          a,
          o.terms.join(', '),
          Object.entries(o.decisions)
            .map(([k, x]) => k + ': ' + x)
            .join('; ') || '—',
        ]),
      ),
    );
    d.append(
      table(
        ['Session / step', 'Action', 'Message', 'Exact time', 'Delay', 'Guard checks'],
        v.execution.map((r) => [
          r.event[0] + ':' + r.event[1],
          r.event[2] +
            (r.event[4] ? ' / ' + r.event[4] : '') +
            (r.event[3] >= 0 ? ' / alternative ' + r.event[3] : ''),
          r.message || '—',
          r.time,
          r.delay,
          r.guards
            .map((g) => g.clock + ': ' + g.age + ' ' + g.operator + ' ' + g.limit)
            .join('; ') || '—',
        ]),
      ),
    );
    n.append(d);
  }
  return n;
}
function renderQuery(r, n) {
  clear(n);
  n.hidden = false;
  n.append(add(el('div', undefined, 'result-head'), tag(r.status), el('code', r.formula || '')));
  n.append(
    metrics([
      [r.worlds, 'Reachable worlds'],
      [r.roots, 'Eligible roots'],
      [r.satisfying_roots, 'Satisfying roots'],
    ]),
  );
  if (r.witness) n.append(renderWitness(r.witness));
  else
    n.append(
      el(
        'p',
        'No eligible root satisfies this formula in the complete finite quotient.',
        'lab-notice',
      ),
    );
}
$('verify').onclick = () => {
  if (busy) return;
  if (!$('formula').value.trim()) {
    status(
      'queryStatus',
      'Enter a formula first, for example by choosing “Use EF” next to a declared proposition.',
      true,
    );
    $('formula').focus();
    return;
  }
  run('queryStatus', 'Exploring zones and evaluating formula…', async () => {
    clearResult('queryResult');
    delete evidence.query;
    refreshExport();
    delete evidence.native;
    const s = source();
    const r = await request('/api/timed-lab', {
      operation: 'query',
      source: s,
      formula: $('formula').value,
      depth: $('cut').value === '' ? null : Number($('cut').value),
    });
    renderQuery(r, $('queryResult'));
    showAtoms(r.vocabulary);
    evidence.query = { source: s, result: r };
    refreshExport();
    status(
      'queryStatus',
      r.status.toUpperCase() +
        ' · ' +
        r.zone_nodes +
        ' symbolic zones · ' +
        r.edges +
        ' discrete edges',
    );
  });
};
function downloadText(filename, text, type = 'text/plain') {
  const a = el('a');
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function renderNta(r) {
  const n = clear($('ntaResult'));
  n.hidden = false;
  const m = r.metadata,
    factor = !!m.session_count;
  n.append(
    metrics([
      [r.components.length, 'Automata'],
      [
        m.location_counts.slice(0, factor ? m.session_count : 1).reduce((a, b) => a + b, 0),
        'Execution locations (sum)',
      ],
      [m.clock_count, 'Clocks'],
      [m.max_actions, 'Max. actions (syntactic)'],
    ]),
  );
  n.append(
    el(
      'p',
      m.observer_factorisation
        ? 'Experimental observer factorisation: each label synchronizes one session, a common anchor and the required observer factors. Fixed terms are not encoded as locations. Not yet time-verified. Source p1 must be translated to ' +
            m.atom_rewrite.p1 +
            ' for raw NTA queries.'
        : factor
          ? 'Experimental factorised export: each label synchronizes one session and all observer automata. Not yet time-verified. Source p1 must be translated to ' +
            m.atom_rewrite.p1 +
            ' for raw NTA queries.'
          : 'Generated, not yet time-verified. Locations include branches that may be infeasible. Each action label synchronizes the execution component and all observation components.',
      'lab-notice',
    ),
  );
  const controls = el('div', undefined, 'lab-controls'),
    comp = el('select'),
    loc = el('select'),
    body = el('div');
  comp.setAttribute('aria-label', 'Automaton component');
  loc.setAttribute('aria-label', 'Automaton location');
  r.components.forEach((c, i) => {
    const o = el('option', c.name);
    o.value = i;
    comp.append(o);
  });
  controls.append(add(el('label', 'Component'), comp), add(el('label', 'Location'), loc));
  n.append(controls, body);
  function draw() {
    clear(body);
    const i = Number(comp.value),
      c = r.components[i],
      l = Number(loc.value),
      out = c.edges.filter((e) => e.from === l),
      incoming = c.edges.filter((e) => e.to === l);
    const neighbors = Array.from(new Set(out.map((e) => e.to).filter((x) => x !== l))).slice(0, 8),
      W = 660,
      H = Math.max(160, neighbors.length * 58 + 45),
      svg = svgEl('svg', {
        viewBox: `0 0 ${W} ${H}`,
        class: 'nta-diagram',
        role: 'img',
        'aria-label': 'Selected location and outgoing neighbors',
      });
    svg.append(
      svgEl('rect', {
        x: 20,
        y: H / 2 - 24,
        width: 120,
        height: 48,
        rx: 8,
        fill: '#fff',
        stroke: '#000',
      }),
      svgEl(
        'text',
        { x: 80, y: H / 2 + 4, 'text-anchor': 'middle', class: 'plot-label' },
        'S' + l + (l === 0 ? ' · initial' : ''),
      ),
    );
    for (const [j, v] of neighbors.entries()) {
      const y = 35 + j * 58,
        labels = out.filter((e) => e.to === v).map((e) => 'L' + e.label);
      svg.append(
        svgEl('path', {
          d: `M140 ${H / 2} L493 ${y} l-8 -4 m8 4 l-8 4`,
          fill: 'none',
          stroke: '#8c8c8c',
        }),
        svgEl(
          'text',
          { x: 315, y: (H / 2 + y) / 2 - 5, 'text-anchor': 'middle', class: 'plot-label' },
          labels.slice(0, 3).join(', ') + (labels.length > 3 ? ' …' : ''),
        ),
        svgEl('rect', {
          x: 495,
          y: y - 18,
          width: 142,
          height: 36,
          rx: 6,
          fill: '#fff',
          stroke: '#8c8c8c',
        }),
        svgEl('text', { x: 565, y: y + 4, 'text-anchor': 'middle', class: 'plot-label' }, 'S' + v),
      );
    }
    if (!neighbors.length)
      svg.append(
        svgEl(
          'text',
          { x: 245, y: H / 2 + 4, class: 'plot-label' },
          'No outgoing edge to another location',
        ),
      );
    body.append(
      svg,
      el(
        'p',
        `${incoming.length} incoming / ${out.length} outgoing transitions. Diagram shows up to 8 distinct outgoing neighbors; tables list every edge.`,
        'muted',
      ),
    );
    if (factor) {
      const w = m.local_states[i][l];
      if (i < m.session_count)
        body.append(
          el('h3', 'Session execution state'),
          el('p', w.phase.join(' / ')),
          el('p', 'Foreign binding steps: ' + (w.foreign_bindings.join(', ') || 'none')),
        );
      else {
        const f = m.observer_factors?.[i - m.session_count];
        body.append(
          el('h3', f ? 'Local observation factor' : 'Local observation'),
          el('p', 'Terms: ' + (w.terms.join(', ') || 'none')),
          el(
            'p',
            'Private memory: ' +
              (Object.entries(w.decisions)
                .map(([k, v]) => k + ' = ' + v)
                .join('; ') || 'none'),
          ),
        );
        if (f) {
          body.append(
            el(
              'p',
              'Owner: ' +
                f.owner +
                ' · ' +
                f.kind +
                ' · domain: ' +
                (f.key || f.terms.join(', ') || 'constant'),
              'muted',
            ),
          );
          const d = el('details');
          d.append(
            el('summary', 'Fixed terms known to ' + f.owner),
            el('p', m.constant_terms[f.owner].join(', ') || 'none'),
          );
          body.append(d);
        }
      }
    }
    const w = m.worlds?.find((w) => w.tuple[i] === l);
    if (w) {
      if (i === 0) {
        body.append(
          el('h3', 'Execution state'),
          el('p', w.phases.map((p, j) => 'Session ' + (j + 1) + ': ' + p.join(' / ')).join(' · ')),
          el('p', 'True atoms: ' + (w.atoms.join(', ') || 'none')),
        );
      } else {
        const o = w.observations[Object.keys(m.agents).find((a) => m.agents[a] === i)];
        body.append(
          el('h3', 'Local observation'),
          el('p', 'Terms: ' + o.terms.join(', ')),
          el(
            'p',
            'Private memory: ' +
              (Object.entries(o.decisions)
                .map(([k, v]) => k + ' = ' + v)
                .join('; ') || 'none'),
          ),
        );
      }
    }
    function transitions(es, title, next) {
      const d = el('details');
      d.open = title === 'Outgoing transitions';
      d.append(
        el('summary', title + ' · ' + es.length),
        table(
          ['Label', 'From → to', 'Source event', 'Guards / resets', 'Inspect'],
          es.map((e) => {
            const ev = m.events[e.label],
              b = el('button', 'S' + e[next], 'secondary');
            b.onclick = () => {
              loc.value = e[next];
              draw();
            };
            return [
              'L' + e.label,
              `S${e.from} → S${e.to}`,
              `${ev.event[0]}:${ev.event[1]} ${ev.event[2]} ${ev.event[4] || ''}`,
              e.guards
                .map((g) => 'x' + g[0] + ' ' + g[1] + ' ' + g[2])
                .concat(e.resets.map((x) => 'reset x' + x))
                .join('; ') || '—',
              b,
            ];
          }),
        ),
      );
      body.append(d);
    }
    transitions(out, 'Outgoing transitions', 'to');
    transitions(incoming, 'Incoming transitions', 'from');
  }
  function selectComp() {
    clear(loc);
    const c = r.components[Number(comp.value)];
    for (let i = 0; i < c.locations; i++) {
      const o = el('option', 'S' + i + (i === 0 ? ' (initial)' : ''));
      o.value = i;
      loc.append(o);
    }
    draw();
  }
  comp.onchange = selectComp;
  loc.onchange = draw;
  selectComp();
  const text = el('details');
  text.append(el('summary', 'Raw NTA source'), el('pre', r.model, 'ab-preview'));
  n.append(text);
}
$('compileNta').onclick = () =>
  run('ntaStatus', 'Generating guarded NTA…', async () => {
    nta = null;
    clearResult('ntaResult');
    delete evidence.nta;
    refreshExport();
    const s = source(),
      r = await request('/api/timed-lab', {
        operation: 'nta',
        source: s,
        nta_mode: $('ntaMode').value,
      });
    nta = r;
    renderNta(r);
    evidence.nta = { source: s, result: r };
    refreshExport();
    status(
      'ntaStatus',
      'Generated · ' +
        r.components.length +
        ' automata · ' +
        r.metadata.location_counts
          .slice(0, r.metadata.session_count || 1)
          .reduce((a, b) => a + b, 0) +
        ' execution locations (sum)',
    );
  });
$('ntaMode').onchange = () => {
  clearNativePoint();
  nta = null;
  delete evidence.nta;
  delete evidence.native;
  clearResult('ntaResult');
  clearResult('queryResult');
  status('ntaStatus', 'Translation changed; generate a new NTA.');
  status('queryStatus', 'Translation changed; rerun verification.');
  refreshExport();
  updateEditorAvailability();
};
$('downloadNta').onclick = () => {
  if (nta && !busy) downloadText('model.nta', nta.model);
};
$('downloadObs').onclick = () => {
  if (nta && !busy) downloadText('kp_message.obs', nta.observers);
};
$('downloadNtaMap').onclick = () => {
  if (nta && !busy)
    downloadText('bridge_metadata.json', JSON.stringify(nta.metadata, null, 2), 'application/json');
};
$('nativeVariant').onchange = () => {
  clearNativePoint();
  delete evidence.native;
  clearResult('queryResult');
  status('queryStatus', 'Native translator changed; rerun verification.');
  refreshExport();
};
$('compareNative').onclick = () =>
  run('queryStatus', 'Comparing source DBM and native C++ / SMT…', async () => {
    clearResult('queryResult');
    delete evidence.native;
    delete evidence.query;
    refreshExport();
    if ($('cut').value === '')
      throw Error('Choose an explicit action cut (0–40) for native comparison');
    const s = source(),
      formula = $('formula').value,
      depth = Number($('cut').value);
    const response = await fetch('/api/timed-lab', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        operation: 'compare_native',
        source: s,
        formula,
        depth,
        nta_mode: $('ntaMode').value,
        native_variant: $('nativeVariant').value,
      }),
    });
    const r = await response.json();
    if (!response.ok || !r.source_status) throw Error(r.error || 'No native verdict');
    const n = clear($('queryResult'));
    n.hidden = false;
    n.append(
      el(
        'h3',
        r.agreement && r.status === 'complete' ? 'Backend agreement' : 'No combined verdict',
      ),
      metrics([
        [r.source_status.toUpperCase(), 'Source DBM'],
        [r.native_status.toUpperCase(), 'Native BMC'],
        [r.native_depth, 'Native cut'],
      ]),
      el(
        'p',
        'Native translator: ' +
          (r.native_variant || 'archive') +
          '. Exact action cut ' +
          r.action_cut +
          '; alternatives 0..' +
          r.native_depth +
          ' native steps. Native witness: ' +
          r.witness_status +
          '.',
        'lab-notice',
      ),
    );
    if (r.native_witness) {
      n.append(
        el('h3', 'Replayed native root execution'),
        table(
          ['Session / step', 'Action', 'Exact time'],
          r.native_witness.source_events.map((e) => [
            e.event[0] + ':' + e.event[1],
            e.event[2] + ' ' + e.event[4],
            e.time,
          ]),
        ),
      );
    }
    evidence.native = { source: s, result: r };
    refreshExport();
    status(
      'queryStatus',
      r.status === 'complete'
        ? 'Agreement · ' + r.native_status.toUpperCase() + ' · exact cut ' + r.action_cut
        : 'UNKNOWN / ' + r.error,
      r.status !== 'complete',
    );
  });
const svgNS = 'http://www.w3.org/2000/svg';
function svgEl(tag, attrs = {}, text) {
  const e = document.createElementNS(svgNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  if (text !== undefined) e.textContent = text;
  return e;
}
function rational(s) {
  const p = String(s).split('/');
  return Number(p[0]) / (p.length === 2 ? Number(p[1]) : 1);
}
function sectionPanel(r) {
  const n = el('div', undefined, 'section-panel'),
    names = r.certificate.parameter_order;
  if (names.length < 2) return { node: n, first: null };
  n.append(
    el('h3', 'Exact two-axis section'),
    el(
      'p',
      'Choose the visible axes. Other coordinates are fixed at the values below. The first section is cut through a boundary of the goal, where the goal has one. The plot draws closures; edges and vertices have their own classifications. Select a cell to inspect its exact representative.',
      'muted',
    ),
  );
  const controls = el('div', undefined, 'lab-controls'),
    x = el('select'),
    y = el('select'),
    goal = el('select'),
    fields = el('div', undefined, 'lab-controls'),
    msg = el('p', 'Select Draw section.', 'run-status'),
    out = el('div');
  x.setAttribute('aria-label', 'Section X axis');
  y.setAttribute('aria-label', 'Section Y axis');
  goal.setAttribute('aria-label', 'Section goal');
  for (const k of names) {
    for (const sel of [x, y]) {
      const o = el('option', k);
      o.value = k;
      sel.append(o);
    }
  }
  y.value = names[1];
  for (const k of Object.keys(r.goals)) {
    const o = el('option', k);
    o.value = k;
    goal.append(o);
  }
  if (Object.hasOwn(r.goals, 'wrong_completion_possible')) goal.value = 'wrong_completion_possible';
  const button = el('button', 'Draw section', 'secondary');
  controls.append(
    add(el('label', 'Horizontal axis'), x),
    add(el('label', 'Vertical axis'), y),
    add(el('label', 'Goal'), goal),
    button,
  );
  n.append(controls, fields, msg, out);
  const vals = Object.fromEntries(names.map((k) => [k, String(r.request.box[k]) + '/2']));
  let last = null;
  function invalidate() {
    last = null;
    clear(out);
    msg.textContent = 'Coordinates changed; draw a new section.';
    delete evidence.section;
    refreshExport();
  }
  function axesChanged() {
    if (x.value === y.value) y.value = names.find((k) => k !== x.value);
    clear(fields);
    for (const k of names.filter((k) => k !== x.value && k !== y.value)) {
      const input = el('input');
      input.value = vals[k];
      input.className = 'coordinate-input';
      input.setAttribute('aria-label', 'Fixed ' + k);
      input.oninput = () => {
        vals[k] = input.value;
        invalidate();
      };
      fields.append(add(el('label', 'Fixed ' + k), input));
    }
    invalidate();
  }
  x.onchange = y.onchange = axesChanged;
  /* Where to cut first. A section through the middle of the box is often of one colour.
     A facet lies in one classification plane and has a full-dimensional region on each
     side inside the box. If the goal is met on one of the three and violated on another,
     a section through the facet's representative, along an axis that the plane depends
     on, shows both. Preferred, in this order: two regions that differ, a facet inside
     the box that differs from its regions, a facet on the box; then the simplest fixed
     coordinates. */
  function boundary(name) {
    const planes = r.certificate.classification_planes,
      put = (signs, j, v) => signs.map((s, i) => (i === j ? v : s)).join(),
      full = new Map(
        r.cells.filter((c) => c.dimension === names.length).map((c) => [c.signs.join(), c]),
      );
    let best = null;
    for (const facet of r.cells) {
      const j = facet.signs.indexOf(0);
      if (facet.dimension !== names.length - 1 || j < 0 || facet.signs.indexOf(0, j + 1) >= 0)
        continue;
      const sides = [1, -1].map((s) => full.get(put(facet.signs, j, s))).filter(Boolean),
        states = [facet, ...sides].map((c) => c.goals[name]);
      if (!states.includes('meets') || !states.includes('violates')) continue;
      const across = names.filter((_, i) => Number(planes[j][i]) !== 0),
        axes = [across[0], across[1] || names.find((k) => k !== across[0])],
        fixed = names.filter((k) => !axes.includes(k)),
        at = Object.fromEntries(names.map((k, i) => [k, facet.representative[i]])),
        rank = sides.length < 2 ? 2 : states[1] !== states[2] ? 0 : 1,
        cost = [rank, Math.max(1, ...fixed.map((k) => Number(at[k].split('/')[1] || 1)))];
      if (!best || cost[0] < best.cost[0] || (cost[0] === best.cost[0] && cost[1] < best.cost[1]))
        best = { axes, fixed, at, cost };
    }
    return best;
  }
  // With two parameters the section is the whole box and there is nothing to choose.
  const cut =
    names.length > 2 &&
    [goal.value, ...Object.keys(r.goals)]
      .map((name) => ({ name, found: boundary(name) }))
      .find((c) => c.found);
  if (cut) {
    goal.value = cut.name;
    [x.value, y.value] = names.filter((k) => cut.found.axes.includes(k));
    for (const k of cut.found.fixed) vals[k] = cut.found.at[k];
  }
  axesChanged();
  function draw() {
    if (!last) return;
    clear(out);
    const a = last,
      W = 680,
      H = 410,
      L = 70,
      T = 22,
      R = 20,
      B = 55,
      dx = W - L - R,
      dy = H - T - B;
    const sx = (v) => L + (rational(v) / a.box[0]) * dx,
      sy = (v) => T + dy - (rational(v) / a.box[1]) * dy;
    const svg = svgEl('svg', {
      viewBox: `0 0 ${W} ${H}`,
      role: 'group',
      'aria-label': 'Exact two dimensional parameter section',
      class: 'section-svg',
    });
    svg.append(svgEl('rect', { x: L, y: T, width: dx, height: dy, fill: '#fff', stroke: '#000' }));
    for (let i = 0; i <= 5; i++) {
      const u = L + (dx * i) / 5,
        v = T + dy - (dy * i) / 5;
      svg.append(
        svgEl('line', {
          x1: u,
          y1: T,
          x2: u,
          y2: T + dy,
          stroke: '#d2d2d2',
          'stroke-dasharray': '1.5 3',
        }),
        svgEl('line', {
          x1: L,
          y1: v,
          x2: L + dx,
          y2: v,
          stroke: '#d2d2d2',
          'stroke-dasharray': '1.5 3',
        }),
        svgEl(
          'text',
          { x: u, y: T + dy + 20, 'text-anchor': 'middle', class: 'plot-label' },
          String(Number(((a.box[0] * i) / 5).toFixed(4))),
        ),
        svgEl(
          'text',
          { x: L - 9, y: v + 4, 'text-anchor': 'end', class: 'plot-label' },
          String(Number(((a.box[1] * i) / 5).toFixed(4))),
        ),
      );
    }
    const colors = { meets: '#004488', violates: '#bb5566', unknown: '#ddaa33' };
    const choose = (c) => {
      if (busy) return;
      setCoordinates(names, c.representative);
      status(
        'pointStatus',
        'Selected ' + c.id + ' (section ' + c.dimension + 'D); run exact point verification.',
      );
    };
    for (const c of [...a.cells].sort((a, b) => b.dimension - a.dimension)) {
      const color = colors[c.goals[goal.value]] || colors.unknown;
      let shape;
      const p = c.vertices.map((v) => [sx(v[0]), sy(v[1])]);
      if (c.dimension === 2)
        shape = svgEl('polygon', {
          points: p.map((v) => v.join(',')).join(' '),
          fill: color,
          'fill-opacity': '.48',
          stroke: 'none',
        });
      else if (c.dimension === 1)
        shape = svgEl('line', {
          x1: p[0][0],
          y1: p[0][1],
          x2: p[1][0],
          y2: p[1][1],
          stroke: color,
          'stroke-width': 4,
        });
      else
        shape = svgEl('circle', {
          cx: p[0][0],
          cy: p[0][1],
          r: 5,
          fill: color,
          stroke: '#fff',
          'stroke-width': 1,
        });
      shape.setAttribute('tabindex', '0');
      shape.setAttribute('role', 'button');
      shape.setAttribute('aria-label', c.id + ' ' + c.dimension + 'D ' + c.goals[goal.value]);
      shape.append(svgEl('title', {}, c.id + ' · ' + c.dimension + 'D · ' + c.goals[goal.value]));
      shape.onclick = () => choose(c);
      shape.onkeydown = (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          choose(c);
        }
      };
      svg.append(shape);
    }
    svg.append(
      svgEl(
        'text',
        { x: L + dx / 2, y: H - 10, 'text-anchor': 'middle', class: 'plot-label' },
        a.axes[0],
      ),
      svgEl(
        'text',
        {
          transform: `translate(18 ${T + dy / 2}) rotate(-90)`,
          'text-anchor': 'middle',
          class: 'plot-label',
        },
        a.axes[1],
      ),
    );
    out.append(
      svg,
      el(
        'p',
        '● Meets goal (blue) · ● Violates goal (red) · ● Unknown (yellow). Select boundaries explicitly.',
        'muted',
      ),
      el(
        'p',
        Object.entries(a.dimension_counts)
          .map(([k, v]) => k + 'D: ' + v)
          .join(' · ') +
          ' · fixed: ' +
          (Object.entries(a.fixed)
            .map(([k, v]) => k + '=' + v)
            .join(', ') || 'none'),
        'muted',
      ),
    );
  }
  goal.onchange = () => {
    draw();
    if (last) {
      evidence.section = { ...evidence.section, goal: goal.value };
      refreshExport();
    }
  };
  async function compute(note = '') {
    try {
      last = null;
      clear(out);
      delete evidence.section;
      refreshExport();
      const coords = Object.fromEntries(
        names.map((k) => [k, k === x.value || k === y.value ? '0' : vals[k]]),
      );
      last = await request('/api/timed-lab', {
        operation: 'section',
        source: source(),
        synthesis: config(),
        point: coords,
        axes: [x.value, y.value],
      });
      draw();
      msg.textContent = 'Exact section · ' + last.cells.length + ' cells' + note;
      evidence.section = {
        source: source(),
        configuration: config(),
        goal: goal.value,
        result: last,
      };
      refreshExport();
    } catch (e) {
      msg.textContent = 'UNKNOWN / ' + e.message;
      throw e;
    }
  }
  button.onclick = () => {
    if (busy) return;
    button.disabled = true;
    for (const e of n.querySelectorAll('select,input')) e.disabled = true;
    run('ndStatus', 'Computing exact two-axis section…', async () => {
      await compute();
      status('ndStatus', 'Section complete · ' + last.cells.length + ' cells');
    }).finally(() => {
      button.disabled = false;
      for (const e of n.querySelectorAll('select,input')) e.disabled = false;
    });
  };
  return {
    node: n,
    first: () => compute(cut ? ' · cut through a boundary of ' + cut.name : ''),
  };
}
function renderND(r) {
  const n = clear($('ndResult'));
  n.hidden = false;
  const c = r.certificate,
    section = sectionPanel(r);
  n.append(
    metrics([
      [c.cell_count, 'Exact regions'],
      [c.distinct_reachable_quotients, 'Reachable quotients'],
      [r.counts.unknown, 'Unknown queries'],
    ]),
  );
  n.append(table(['Dimension', 'Regions'], Object.entries(c.dimension_counts)));
  n.append(
    table(
      ['Goal', 'Meets', 'Violates', 'Unknown'],
      Object.entries(r.goals).map(([k, x]) => [k, x.meets, x.violates, x.unknown]),
    ),
    section.node,
  );
  const controls = el('div', undefined, 'region-controls'),
    dimension = el('select');
  dimension.setAttribute('aria-label', 'Region dimension');
  dimension.append(el('option', 'All dimensions'));
  dimension.firstChild.value = 'all';
  for (const d of Object.keys(c.dimension_counts)) {
    const o = el('option', d + 'D');
    o.value = d;
    dimension.append(o);
  }
  const goal = el('select');
  goal.setAttribute('aria-label', 'Goal filter');
  for (const name of ['all', ...Object.keys(r.goals)]) {
    const o = el('option', name === 'all' ? 'All goals' : 'Meets: ' + name);
    o.value = name;
    goal.append(o);
  }
  const info = el('span', undefined, 'muted'),
    prev = el('button', 'Previous', 'secondary'),
    next = el('button', 'Next', 'secondary');
  controls.append(dimension, goal, prev, next, info);
  n.append(controls);
  const listing = el('div', undefined, 'region-scroll');
  n.append(listing);
  let page = 0;
  function list() {
    const cells = r.cells.filter(
      (x) =>
        (dimension.value === 'all' || x.dimension === Number(dimension.value)) &&
        (goal.value === 'all' || x.goals[goal.value] === 'meets'),
    );
    const pages = Math.max(1, Math.ceil(cells.length / 25));
    page = Math.min(page, pages - 1);
    prev.disabled = page === 0;
    next.disabled = page + 1 >= pages;
    info.textContent = cells.length + ' regions · page ' + (page + 1) + '/' + pages;
    clear(listing).append(
      table(
        ['Cell', 'Dim.', ...c.parameter_order, 'Verdicts', 'Inspect'],
        cells.slice(page * 25, page * 25 + 25).map((x) => {
          const btn = el('button', 'Select', 'secondary');
          btn.onclick = () => {
            if (busy) return;
            setCoordinates(c.parameter_order, x.representative);
            status('pointStatus', 'Selected ' + x.id + '; run exact point verification.');
          };
          return [
            x.id,
            x.dimension,
            ...x.representative,
            x.queries.map((q) => q.name + ': ' + q.status.toUpperCase()).join('; '),
            btn,
          ];
        }),
      ),
    );
  }
  dimension.onchange = goal.onchange = () => {
    page = 0;
    list();
  };
  prev.onclick = () => {
    page--;
    list();
  };
  next.onclick = () => {
    page++;
    list();
  };
  list();
  const rep = r.cells.find((x) => x.dimension === c.parameter_order.length) || r.cells[0];
  setCoordinates(c.parameter_order, rep.representative);
  $('pointPanelLab').hidden = false;
  const q = clear($('nativePointQuery'));
  for (const name of Object.keys(r.request.queries)) {
    const o = el('option', name);
    o.value = name;
    q.append(o);
  }
  $('nativePointCut').value = r.request.depth_mode === 'exact' ? r.request.depth : 6;
  $('nativePointCut').readOnly = r.request.depth_mode === 'exact';
  $('reclassifyCut').hidden = r.request.depth_mode === 'exact';
  return section.first;
}
function setCoordinates(names, values) {
  const n = clear($('coordinates'));
  names.forEach((name, i) => {
    const label = el('label', name),
      input = el('input');
    input.className = 'coordinate-input';
    input.value = values[i];
    input.dataset.parameter = name;
    input.oninput = () => {
      delete evidence.point;
      clearNativePoint();
      clearResult('pointResult');
      status('pointStatus', 'Point changed; verify again.');
      refreshExport();
    };
    label.append(input);
    n.append(label);
  });
  delete evidence.point;
  clearNativePoint();
  clearResult('pointResult');
  refreshExport();
}
$('synthesize').onclick = () => {
  if (busy) return;
  if (!$('config').value.trim()) {
    // Sources that were generated or edited come without one: show where it goes.
    $('config').closest('details').open = true;
    status(
      'ndStatus',
      'This source has no synthesis configuration. Enter the parameter assignments, queries and goals above, or choose a preset that has them.',
      true,
    );
    return;
  }
  run('ndStatus', 'Eliminating timestamps and classifying exact regions…', async () => {
    nd = null;
    delete evidence.synthesis;
    delete evidence.point;
    clearNativePoint();
    delete evidence.section;
    clearResult('ndResult');
    clearResult('pointResult');
    $('pointPanelLab').hidden = true;
    refreshExport();
    const s = source(),
      q = config();
    const r = await request('/api/timed-lab', { operation: 'synthesis', source: s, synthesis: q });
    nd = r;
    const firstSection = renderND(r);
    evidence.synthesis = { source: s, configuration: q, result: r };
    refreshExport();
    // The regions come with a picture: the first section is drawn without a further click.
    if (firstSection) await firstSection().catch(() => {});
    status(
      'ndStatus',
      'Complete · ' +
        r.certificate.cell_count +
        ' regions · ' +
        r.counts.sat +
        ' SAT / ' +
        r.counts.unsat +
        ' UNSAT',
    );
  });
};
$('inspect').onclick = () =>
  run('pointStatus', 'Rechecking exact point with DBM zones…', async () => {
    clearResult('pointResult');
    delete evidence.point;
    clearNativePoint();
    refreshExport();
    const p = Object.fromEntries(
      [...$('coordinates').querySelectorAll('input')].map((x) => [x.dataset.parameter, x.value]),
    );
    const s = source(),
      q = config();
    const r = await request('/api/timed-lab', {
      operation: 'point',
      source: s,
      synthesis: q,
      point: p,
    });
    const n = clear($('pointResult'));
    n.hidden = false;
    n.append(
      el(
        'p',
        'Cell ' +
          r.cell.id +
          ' · ' +
          r.cell.dimension +
          'D · ' +
          r.zone_nodes +
          ' zones · region and DBM agreement validated.',
        'lab-notice',
      ),
    );
    for (const query of r.result.queries) {
      const block = el('div');
      renderQuery(query, block);
      n.append(block);
    }
    evidence.point = { source: s, configuration: q, result: r };
    refreshExport();
    status('pointStatus', 'Exact point independently validated.');
  });
function clearNativePoint() {
  delete evidence.native_point;
  clearResult('nativePointResult');
  status('nativePointStatus', '');
  refreshExport();
}
$('nativePointQuery').onchange = $('nativePointCut').oninput = clearNativePoint;
$('reclassifyCut').onclick = () => {
  if (busy) return;
  const raw = $('nativePointCut').value.trim(),
    cut = Number(raw);
  if (!raw || !Number.isInteger(cut) || cut < 0 || cut > 40) {
    status('nativePointStatus', 'Choose an integer action cut 0–40.', true);
    return;
  }
  const q = config();
  q.depth_mode = 'exact';
  q.depth = cut;
  $('config').value = JSON.stringify(q, null, 2);
  $('config').dispatchEvent(new Event('input'));
  $('synthesize').click();
};
$('nativePoint').onclick = () =>
  run('nativePointStatus', 'Checking rational point with native C++ / SMT…', async () => {
    clearNativePoint();
    const p = Object.fromEntries(
      [...$('coordinates').querySelectorAll('input')].map((x) => [x.dataset.parameter, x.value]),
    );
    const s = source(),
      q = config();
    if ($('nativePointCut').value.trim() === '') throw Error('Choose an explicit action cut');
    const cut = Number($('nativePointCut').value);
    if (!Number.isInteger(cut) || cut < 0 || cut > 40)
      throw Error('Action cut must be an integer 0–40');
    const r = await request('/api/timed-lab', {
      operation: 'native_point',
      source: s,
      synthesis: q,
      point: p,
      query: $('nativePointQuery').value,
      depth: cut,
      nta_mode: $('ntaMode').value,
      native_variant: $('nativeVariant').value,
    });
    const n = clear($('nativePointResult'));
    n.hidden = false;
    n.append(
      el('p', 'Cell ' + r.cell.id + ' · ' + r.cell.dimension + 'D · ' + r.formula, 'lab-notice'),
    );
    n.append(
      table(
        ['Method / scope', 'Verdict'],
        [
          ['Synthesis region (' + r.synthesis_depth_mode + ')', tag(r.region_status)],
          ['Original-unit DBM (region scope)', tag(r.dbm_region_status)],
          ['DBM (exact cut ' + r.native_action_cut + ')', tag(r.dbm_exact_status)],
          ['Native C++ / SMT (exact cut ' + r.native_action_cut + ')', tag(r.native_status)],
        ],
      ),
    );
    n.append(
      el(
        'p',
        r.native_region_comparable
          ? 'Native and synthesis scopes match.'
          : 'Different scopes: native verdict is NOT a verdict for the all-reachable region.',
        'lab-notice',
      ),
    );
    if (r.time_scale)
      n.append(
        el(
          'p',
          'Exact integer time scale: ×' +
            r.time_scale +
            '; original-unit and scaled DBM graphs ' +
            (r.scale_dbm_agreement ? 'agree.' : 'not validated.'),
        ),
      );
    if (r.native_status === 'sat' && !r.original_unit_witness)
      n.append(
        el('p', 'Solver SAT; a separately replayed root witness is unavailable.', 'lab-notice'),
      );
    if (r.original_unit_witness)
      n.append(
        table(
          ['Source action', 'Time (original units)'],
          r.original_unit_witness.events.map((x) => [x.event.join(' / '), x.time]),
        ),
      );
    if (r.error) n.append(el('p', r.error, 'lab-notice'));
    evidence.native_point = { source: s, configuration: q, result: r };
    refreshExport();
    status(
      'nativePointStatus',
      r.status === 'complete'
        ? 'Native point audit complete.'
        : 'PARTIAL / native verdict not established.',
      r.status !== 'complete',
    );
  });
$('export').onclick = () => {
  const a = el('a');
  a.href = URL.createObjectURL(
    new Blob(
      [
        JSON.stringify(
          {
            format: 'TimeSec-K timed lab v2',
            tool_version: document.querySelector('meta[name="timesec-version"]')?.content || null,
            evidence,
          },
          null,
          2,
        ),
      ],
      { type: 'application/json' },
    ),
  );
  a.download = 'timesec-timed-lab-evidence.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
if (location.hash === '#graphPanel') {
  $('graphPanel').open = true;
}
async function initialSource() {
  let raw = null;
  try {
    raw = sessionStorage.getItem('timesec-studio-handoff-v1');
    sessionStorage.removeItem('timesec-studio-handoff-v1');
  } catch (e) {}
  if (!raw) {
    await loadPreset();
    return;
  }
  await run('sourceStatus', 'Validating Studio source…', async () => {
    const p = JSON.parse(raw);
    const r = await request('/api/timed-lab', { operation: 'vocabulary', source: p.source });
    if (r.source_sha256 !== p.source_sha256) throw Error('Studio source identity mismatch');
    currentPreset = 'custom';
    installSource(
      {
        source: p.source,
        vocabulary: r.vocabulary,
        backend: r.backend,
        synthesis: p.synthesis,
        formula: p.formula,
      },
      'Studio source revalidated; no previous verdict imported.',
    );
  });
}
initialSource();
