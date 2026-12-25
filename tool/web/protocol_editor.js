/* Explicit declarative editor. No inference of keys, generation, clocks or trust. */
(function (root) {
  'use strict';
  const required = [
    'agents',
    'public',
    'inverses',
    'initial',
    'extra_generation',
    'timed_generation',
    'target_term',
  ];
  const optional = [
    'description',
    'delivery_choices',
    'receiver_checks',
    'observe_receiver_decisions',
    'receiver_deadlines',
    'received_term_max_age',
    'receiver_timing_observations',
    'receiver_bindings',
    'binding_relays',
  ];
  const slotFields = [
    'extra_generation',
    'timed_generation',
    'delivery_choices',
    'receiver_checks',
    'receiver_deadlines',
    'received_term_max_age',
    'receiver_timing_observations',
    'receiver_bindings',
  ];
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const obj = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);
  const copy = (x) => JSON.parse(JSON.stringify(x));
  const dict = () => Object.create(null);
  const lines = (x) =>
    x
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
  const terms = (x) =>
    x
      .split(/[;,\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  function assert(ok, msg) {
    if (!ok) throw Error(msg);
  }
  // JSON.parse alone silently collapses duplicate members. Reject them before editing.
  function parsePolicy(raw) {
    const p = JSON.parse(raw);
    let i = 0;
    function ws() {
      while (/\s/.test(raw[i] || 'x')) i++;
    }
    function str() {
      const start = i++;
      while (i < raw.length) {
        const c = raw[i++];
        if (c === '\\') i++;
        else if (c === '"') return JSON.parse(raw.slice(start, i));
      }
      throw Error('Invalid JSON string');
    }
    function value(depth = 0) {
      assert(depth < 80, 'JSON nesting limit exceeded.');
      ws();
      const c = raw[i];
      if (c === '{') {
        i++;
        ws();
        const seen = new Set();
        if (raw[i] === '}') {
          i++;
          return;
        }
        while (true) {
          ws();
          const k = str();
          assert(!seen.has(k), 'Duplicate JSON member: ' + k);
          seen.add(k);
          ws();
          i++;
          value(depth + 1);
          ws();
          if (raw[i++] === '}') return;
        }
      } else if (c === '[') {
        i++;
        ws();
        if (raw[i] === ']') {
          i++;
          return;
        }
        while (true) {
          value(depth + 1);
          ws();
          if (raw[i++] === ']') return;
        }
      } else if (c === '"') str();
      else {
        while (i < raw.length && !/[\s,}\]]/.test(raw[i])) i++;
      }
    }
    value();
    assert(obj(p), 'Key policy must be a JSON object.');
    assert(
      Object.keys(p).every((k) => required.includes(k) || optional.includes(k)),
      'Unsupported policy member. Use the source editor instead.',
    );
    assert(
      required.every((k) => own(p, k)),
      'Key policy lacks required members. Repair the source or clear it to start a new draft.',
    );
    const stringList = (a) => Array.isArray(a) && a.every((x) => typeof x === 'string');
    for (const k of ['agents', 'public']) assert(stringList(p[k]), k + ' must be a string list.');
    for (const k of ['initial', 'extra_generation', 'timed_generation'])
      assert(
        obj(p[k]) && Object.values(p[k]).every(stringList),
        k + ' must map names to string lists.',
      );
    for (const k of ['inverses', 'receiver_checks', 'receiver_bindings'])
      if (own(p, k))
        assert(
          obj(p[k]) && Object.values(p[k]).every((v) => typeof v === 'string'),
          k + ' must map names to strings.',
        );
    for (const k of ['receiver_deadlines', 'received_term_max_age'])
      if (own(p, k))
        assert(
          obj(p[k]) && Object.values(p[k]).every(Number.isInteger),
          k + ' must map slots to integers.',
        );
    if (own(p, 'delivery_choices'))
      assert(
        obj(p.delivery_choices) &&
          Object.values(p.delivery_choices).every(
            (v) =>
              obj(v) &&
              Object.keys(v).length === 2 &&
              typeof v.drop === 'boolean' &&
              stringList(v.inject),
          ),
        'Malformed delivery choices.',
      );
    if (own(p, 'receiver_timing_observations'))
      assert(
        obj(p.receiver_timing_observations) &&
          Object.values(p.receiver_timing_observations).every(stringList),
        'Malformed timing reports.',
      );
    if (own(p, 'binding_relays')) assert(stringList(p.binding_relays), 'Malformed binding relays.');
    if (own(p, 'observe_receiver_decisions'))
      assert(typeof p.observe_receiver_decisions === 'boolean', 'Malformed decision memory.');
    assert(
      typeof p.target_term === 'string' &&
        (!own(p, 'description') || typeof p.description === 'string'),
      'Malformed target or description.',
    );
    return p;
  }
  function parseAB(raw) {
    const result = [];
    for (const [i, l] of raw.split(/\r?\n/).entries()) {
      const line = l.trim();
      if (!line || line.startsWith('#') || line.startsWith('//')) continue;
      const m = line.match(/^(?:(\d+)\s*[:.)]\s*)?([A-Z])\s*->\s*([A-Z])\s*:\s*(.+?)\s*$/);
      assert(
        m && (!m[1] || Number(m[1]) === result.length + 1) && m[2] !== m[3],
        `Cannot edit source line ${i + 1}; use the Alice–Bob source editor.`,
      );
      result.push({ sender: m[2], receiver: m[3], message: m[4] });
    }
    return result;
  }
  function validateRows(rows, mode, sessions) {
    assert(rows.length >= 1 && rows.length <= 12, 'Use 1–12 message rows.');
    const roles = new Set();
    for (const [i, r] of rows.entries()) {
      assert(
        /^[A-Z]$/.test(r.sender) && /^[A-Z]$/.test(r.receiver) && r.sender !== r.receiver,
        `Step ${i + 1}: distinct uppercase roles required.`,
      );
      assert(
        r.message && r.message.length <= 400 && !/[\r\n]/.test(r.message),
        `Step ${i + 1}: enter one message (1–400 characters).`,
      );
      roles.add(r.sender);
      roles.add(r.receiver);
    }
    assert(roles.has('A') && roles.has('B'), 'The schedule must include A and B.');
    if (mode !== 'legacy') {
      assert(
        [...roles].every((x) => ['A', 'B', 'S'].includes(x)),
        'Finite policies support A/B and optional S.',
      );
      assert(rows.length * sessions <= 12, 'Finite import allows at most 12 session-steps.');
    }
    if (mode === 'active')
      assert(
        sessions <= 3 && rows.length <= 6,
        'Active import: at most 3 sessions and 6 steps per session.',
      );
    if (mode === 'joint')
      assert(
        sessions <= 2 && rows.length <= 6,
        'Joint import: at most 2 sessions and 6 steps per session.',
      );
    return roles;
  }
  function checkSlots(p, sessions, n) {
    for (const k of slotFields) for (const slot of Object.keys(p[k] || {})) checkSlot(slot, k);
    for (const slot of p.binding_relays || []) checkSlot(slot, 'binding_relays');
    function checkSlot(slot, k) {
      const m = /^([1-9]\d?):([1-9]\d?)$/.exec(slot);
      assert(
        m && Number(m[1]) <= sessions && Number(m[2]) <= n,
        `${k}: slot ${slot} is outside the schedule.`,
      );
    }
  }
  function freshPolicy() {
    return {
      agents: ['A', 'B', 'I'],
      public: ['A', 'B', 'I'],
      inverses: {},
      initial: { A: [], B: [], I: [] },
      extra_generation: {},
      timed_generation: {},
      target_term: '',
    };
  }
  function serializeRows(rows) {
    return (
      rows.map((r, i) => `${i + 1}. ${r.sender} -> ${r.receiver} : ${r.message}`).join('\n') + '\n'
    );
  }
  function uniqueMap(rows, field) {
    const out = dict();
    for (const [k, v] of rows) {
      assert(k, field + ': enter a key or remove the row.');
      assert(!own(out, k), field + ': duplicate key ' + k);
      out[k] = v;
    }
    return out;
  }
  const api = {
    parsePolicy,
    parseAB,
    validateRows,
    checkSlots,
    freshPolicy,
    serializeRows,
    uniqueMap,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined') return;
  const $ = (id) => document.getElementById(id),
    el = (tag, text, cls) => {
      const a = document.createElement(tag);
      if (text !== undefined) a.textContent = text;
      if (cls) a.className = cls;
      return a;
    };
  let draft = null,
    readers = [];
  const dlg = $('visualEditorDialog');
  function button(label, fn, cls) {
    const b = el('button', label, cls);
    b.type = 'button';
    b.onclick = fn;
    return b;
  }
  function input(value = '', placeholder = '', type = 'text') {
    const e = el('input');
    e.type = type;
    e.value = value ?? '';
    e.placeholder = placeholder;
    e.spellcheck = false;
    return e;
  }
  function area(value = '', placeholder = '') {
    const e = el('textarea');
    e.value = value;
    e.rows = 4;
    e.placeholder = placeholder;
    e.spellcheck = false;
    return e;
  }
  function labeled(label, e, cls) {
    const l = el('label', label, cls);
    l.append(e);
    return l;
  }
  function select(values, v) {
    const s = el('select');
    for (const [key, label] of values) {
      const o = el('option', label);
      o.value = key;
      s.append(o);
    }
    assert(
      values.some((x) => x[0] === v),
      'Unsupported option: ' + v,
    );
    s.value = v;
    return s;
  }
  function checkbox(v) {
    const c = el('input');
    c.type = 'checkbox';
    c.checked = !!v;
    return c;
  }
  function section(title, help, open = false) {
    const e = el('details', undefined, 've-section');
    e.open = open;
    e.append(el('summary', title), el('p', help, 've-help'));
    $('vePolicy').append(e);
    return e;
  }
  function error(msg) {
    $('veError').textContent = msg;
    $('veError').hidden = !msg;
    if (msg) $('veError').scrollIntoView({ block: 'nearest' });
  }
  function readRows() {
    return [...$('veMessages').children].map((r) => ({
      sender: r.querySelector('[data-role=sender]').value.trim(),
      receiver: r.querySelector('[data-role=receiver]').value.trim(),
      message: r.querySelector('[data-role=message]').value.trim(),
    }));
  }
  function updateNumbers() {
    const list = [...$('veMessages').children];
    for (const [i, r] of list.entries()) {
      r.querySelector('.ve-number').textContent = String(i + 1).padStart(2, '0');
      r.querySelector('button').disabled = i !== list.length - 1;
    }
    $('veAddMessage').disabled = list.length >= 12;
    if ($('veSequence').open) renderSequence();
  }
  function renderSequence() {
    const box = $('veSequenceGraph'),
      rows = readRows(),
      roles = [
        ...new Set(rows.flatMap((r) => [r.sender, r.receiver]).filter((x) => /^[A-Z]$/.test(x))),
      ].sort();
    box.replaceChildren();
    if (!roles.length) {
      box.append(el('p', 'Enter participant roles to preview the sequence.', 'muted'));
      return;
    }
    const width = Math.max(560, roles.length * 180 + 100),
      height = 70 + rows.length * 60,
      svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Reference message sequence for one session');
    const node = (tag, attrs, text) => {
      const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
      if (text !== undefined) n.textContent = text;
      svg.append(n);
      return n;
    };
    const x = (r) =>
      roles.length === 1 ? width / 2 : 75 + (roles.indexOf(r) * (width - 150)) / (roles.length - 1);
    for (const r of roles) {
      const xx = x(r);
      node('rect', {
        x: xx - 32,
        y: 5,
        width: 64,
        height: 30,
        rx: 5,
        fill: '#f2f2f2',
        stroke: '#c2c2c2',
      });
      node(
        'text',
        {
          x: xx,
          y: 24,
          'text-anchor': 'middle',
          'font-size': 13,
          'font-weight': 650,
          fill: '#000',
        },
        r,
      );
      node('line', {
        x1: xx,
        y1: 35,
        x2: xx,
        y2: height - 10,
        stroke: '#8c8c8c',
        'stroke-dasharray': '4 4',
      });
    }
    rows.forEach((r, i) => {
      if (!roles.includes(r.sender) || !roles.includes(r.receiver) || r.sender === r.receiver)
        return;
      const start = x(r.sender),
        end = x(r.receiver),
        dir = end > start ? 1 : -1,
        y = 72 + i * 60,
        label = `${i + 1}. ${r.message || '(empty)'}`,
        max = Math.max(8, Math.floor((Math.abs(end - start) - 18) / 7)),
        short = label.length > max ? label.slice(0, max - 1) + '…' : label;
      const txt = node(
        'text',
        {
          x: (start + end) / 2,
          y: y - 11,
          'text-anchor': 'middle',
          'font-size': 12,
          fill: '#000',
        },
        short,
      );
      const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      title.textContent = label;
      txt.append(title);
      node('line', {
        x1: start,
        y1: y,
        x2: end - dir * 9,
        y2: y,
        stroke: '#000',
        'stroke-width': 1.7,
        'data-sequence-edge': i + 1,
      });
      node('polygon', {
        points: `${end},${y} ${end - dir * 9},${y - 4.5} ${end - dir * 9},${y + 4.5}`,
        fill: '#000',
      });
    });
    box.append(svg);
  }
  function messageRow(r) {
    const row = el('div', undefined, 've-message'),
      s = input(r.sender, 'A'),
      t = input(r.receiver, 'B'),
      m = input(r.message, '{Nonce}KB');
    s.maxLength = t.maxLength = 1;
    m.maxLength = 400;
    s.dataset.role = 'sender';
    t.dataset.role = 'receiver';
    m.dataset.role = 'message';
    row.append(
      el('span', '', 've-number'),
      labeled('Sender', s),
      el('span', '→', 've-arrow'),
      labeled('Receiver', t),
      labeled('Message', m, 've-payload'),
      button(
        'Remove',
        () => {
          row.remove();
          updateNumbers();
        },
        've-remove',
      ),
    );
    $('veMessages').append(row);
    updateNumbers();
  }
  function mapEditor(
    parent,
    field,
    entries,
    valueLabel,
    renderValue,
    parseValue,
    keyLabel = 'Name',
  ) {
    const panel = el('div', undefined, 've-map'),
      head = el('div', undefined, 've-heading'),
      list = el('div');
    head.append(
      el('strong', field),
      button('Add row', () => add('', undefined)),
    );
    panel.append(head, list);
    parent.append(panel);
    function add(k, v) {
      const row = el('div', undefined, 've-map-row'),
        key = input(k, keyLabel),
        val = renderValue(v);
      row.append(
        labeled(keyLabel, key),
        labeled(valueLabel, val),
        button('Remove', () => row.remove(), 've-remove'),
      );
      list.append(row);
    }
    for (const [k, v] of entries) add(k, v);
    return () =>
      uniqueMap(
        [...list.children].map((r) => {
          const [key, val] = r.querySelectorAll('input,textarea,select');
          return [key.value.trim(), parseValue(val.value)];
        }),
        field,
      );
  }
  function listText(v) {
    return (v || []).join('; ');
  }
  function buildPolicy(p, mode) {
    $('vePolicy').replaceChildren();
    $('vePolicy').className = 've-policy-stack';
    readers = [];
    if (mode === 'legacy') return;
    const base = section(
      '1 · Agents and keys',
      'No key ownership is inferred. Declare both directions of an asymmetric inverse or a self-inverse symmetric key.',
      true,
    );
    const a = input(listText(p.agents), 'A; B; I'),
      pub = input(listText(p.public), 'A; B; I; KA; KB'),
      target = input(p.target_term, 'Nonce#1'),
      desc = input(p.description || '', 'Optional research note');
    desc.maxLength = 500;
    base.append(
      labeled('Agents (ordered)', a),
      labeled('Public atomic terms', pub),
      labeled('Target atomic term', target),
      labeled('Description', desc),
    );
    const inv = mapEditor(
      base,
      'Key inverses',
      Object.entries(p.inverses),
      'Inverse key',
      (v) => input(v, 'KA-'),
      (v) => v.trim(),
      'Key',
    );
    const initial = mapEditor(
      base,
      'Initial inventories',
      Object.entries(p.initial),
      'Known atomic terms (semicolon separated)',
      (v) => input(listText(v), 'KA-'),
      terms,
      'Agent',
    );
    readers.push((out) => {
      out.agents = terms(a.value);
      out.public = terms(pub.value);
      out.target_term = target.value.trim();
      if (desc.value || own(p, 'description')) out.description = desc.value;
      out.inverses = inv();
      out.initial = initial();
    });
    const gen = section(
      '2 · Explicit term generation',
      'Generation uses grounded session:step slots. Timed generation belongs to reference modes and must match converter resets.',
    );
    for (const [k, title] of [
      ['extra_generation', 'Extra generation'],
      ['timed_generation', 'Timed generation'],
    ]) {
      const read = mapEditor(
        gen,
        title,
        Object.entries(p[k]),
        'Generated atoms (semicolon separated)',
        (v) => input(listText(v), 'Nonce#1'),
        terms,
        'Session:step',
      );
      readers.push((out) => (out[k] = read()));
    }
    if (mode !== 'active') return;
    const sec = section(
      '3 · Active delivery and receiver checks',
      'Candidates use internal grounded term syntax, one per line (e.g. <KA,Nonce#1>). A listed candidate is not automatically derivable. Deadlines and payload age are distinct; reports assume the declared observation semantics.',
      true,
    );
    const slots = new Set();
    for (const k of slotFields.slice(2))
      for (const slot of Object.keys(p[k] || {})) slots.add(slot);
    const list = el('div'),
      mem = checkbox(p.observe_receiver_decisions);
    sec.append(
      labeled('Record own accept/reject decisions', mem, 'check'),
      list,
      button('Add delivery slot', () => addSlot('')),
    );
    function addSlot(slot) {
      const row = el('div', undefined, 've-slot'),
        key = input(slot, '2:2'),
        opts = el('div', undefined, 've-slot-options'),
        drop = checkbox(p.delivery_choices?.[slot]?.drop),
        inject = area((p.delivery_choices?.[slot]?.inject || []).join('\n'), '<KA,Nonce#1>\nA'),
        rule = select(
          [
            ['', 'None'],
            ['ciphertext_shape', 'Ciphertext shape'],
            ['session_nonce', 'Session nonce'],
          ],
          p.receiver_checks?.[slot] || '',
        ),
        deadline = input(p.receiver_deadlines?.[slot] ?? '', 'No limit', 'number'),
        age = input(p.received_term_max_age?.[slot] ?? '', 'No limit', 'number'),
        reports = p.receiver_timing_observations?.[slot] || [],
        repD = checkbox(reports.includes('deadline')),
        repA = checkbox(reports.includes('received_age')),
        binding = input(p.receiver_bindings?.[slot] || '', 'No binding');
      assert(
        reports.every((x) => ['deadline', 'received_age'].includes(x)),
        'Unsupported timing report.',
      );
      for (const c of [deadline, age]) {
        c.min = 0;
        c.max = 10000;
        c.step = 1;
      }
      opts.append(
        labeled('Allow suppression', drop, 'check'),
        labeled('Injected terms (one per line)', inject, 've-wide'),
        labeled('Receiver check', rule),
        labeled('Own response deadline', deadline),
        labeled('Actual payload max age', age),
        labeled('Binding placeholder', binding),
        labeled('Observe deadline result', repD, 'check'),
        labeled('Observe age result', repA, 'check'),
      );
      row.append(
        labeled('Session:step', key),
        opts,
        button('Remove', () => row.remove(), 've-remove'),
      );
      list.append(row);
      row.read = () => ({
        slot: key.value.trim(),
        drop: drop.checked,
        inject: lines(inject.value),
        rule: rule.value,
        deadline: deadline.value,
        age: age.value,
        reports: [
          ...reports.filter(
            (x) => (x === 'deadline' && repD.checked) || (x === 'received_age' && repA.checked),
          ),
          ...(repD.checked && !reports.includes('deadline') ? ['deadline'] : []),
          ...(repA.checked && !reports.includes('received_age') ? ['received_age'] : []),
        ],
        binding: binding.value.trim(),
      });
    }
    for (const slot of slots) addSlot(slot);
    const relay = section(
      '4 · Binding relay chain',
      'Explicit ordered intermediate slots. Only the supported atomic-payload suffix is compiled.',
    );
    const rel = input(listText(p.binding_relays), '2:3; 2:4');
    relay.append(labeled('Ordered intermediate session:step slots', rel));
    readers.push((out) => {
      const records = [...list.children].map((r) => r.read()),
        choices = uniqueMap(
          records.map((x) => [x.slot, { drop: x.drop, inject: x.inject }]),
          'Delivery slots',
        );
      out.delivery_choices = choices;
      for (const k of [
        'receiver_checks',
        'receiver_deadlines',
        'received_term_max_age',
        'receiver_timing_observations',
        'receiver_bindings',
      ])
        delete out[k];
      function put(k, slot, v) {
        if (!own(out, k)) out[k] = dict();
        out[k][slot] = v;
      }
      for (const x of records) {
        if (x.rule) put('receiver_checks', x.slot, x.rule);
        for (const [k, v] of [
          ['receiver_deadlines', x.deadline],
          ['received_term_max_age', x.age],
        ])
          if (v !== '') {
            assert(/^\d+$/.test(v) && Number(v) <= 10000, k + ': enter an integer 0–10000.');
            put(k, x.slot, Number(v));
          }
        if (x.reports.length) put('receiver_timing_observations', x.slot, x.reports);
        if (x.binding) put('receiver_bindings', x.slot, x.binding);
      }
      if (mem.checked || own(p, 'observe_receiver_decisions'))
        out.observe_receiver_decisions = mem.checked;
      else delete out.observe_receiver_decisions;
      const relays = terms(rel.value);
      if (relays.length) out.binding_relays = relays;
      else delete out.binding_relays;
    });
  }
  function policySignature() {
    return JSON.stringify(
      [...$('vePolicy').querySelectorAll('input,textarea,select')].map((e) => [
        e.type,
        e.type === 'checkbox' ? e.checked : e.value,
      ]),
    );
  }
  function generated() {
    assert(draft, 'Open the designer first.');
    const rows = readRows(),
      roles = validateRows(rows, draft.mode, draft.sessions),
      vars = $('veVars').value;
    let raw = draft.ab;
    if (!same(rows, draft.rows)) raw = serializeRows(rows);
    let policy = draft.raw;
    if (draft.mode !== 'legacy') {
      const unchanged = !!draft.raw.trim() && draft.signature === policySignature();
      const out = copy(draft.p);
      if (!unchanged) for (const read of readers) read(out);
      const expected = roles.has('S') ? ['A', 'B', 'I', 'S'] : ['A', 'B', 'I'];
      assert(
        same(out.agents, expected),
        'Declare agents in compiler order: ' + expected.join(', '),
      );
      assert(
        same(Object.keys(out.initial).sort(), [...expected].sort()),
        'Declare an initial inventory for every agent.',
      );
      checkSlots(out, draft.sessions, rows.length);
      assert(out.target_term, 'Declare a target atomic term.');
      if (draft.mode === 'active')
        assert(
          Object.keys(out.delivery_choices || {}).length > 0,
          'Declare at least one active delivery slot.',
        );
      // Preserve original bytes for no-op edits, including field order and whitespace.
      // Report order is meaningful for source roundtrip, but not for check semantics.
      function canon(x) {
        if (Array.isArray(x)) return x.map(canon);
        if (obj(x))
          return Object.fromEntries(
            Object.keys(x)
              .sort()
              .map((k) => [k, canon(x[k])]),
          );
        return x;
      }
      if (!unchanged && (!draft.raw.trim() || !same(canon(out), canon(draft.p))))
        policy = JSON.stringify(out, null, 2);
    }
    return { raw, policy, vars };
  }
  function preview() {
    try {
      const g = generated();
      $('veABPreview').textContent = g.raw;
      $('veJSONPreview').textContent = g.policy;
      error('');
      return g;
    } catch (e) {
      error(e.message);
      return null;
    }
  }
  function open() {
    try {
      const mode = $('knowledgeMode').value,
        sessions = Number($('sessionsInput').value),
        ab = $('abText').value,
        raw = $('policyText').value;
      assert(
        Number.isInteger(sessions) && sessions >= 1 && sessions <= 3,
        'Set a valid session count before opening the designer.',
      );
      const rows = parseAB(ab),
        p = mode === 'legacy' ? null : raw.trim() ? parsePolicy(raw) : freshPolicy();
      draft = { mode, sessions, ab, raw, rows, p };
      $('veContext').textContent = `${mode} · ${sessions} session(s) · source and policy draft`;
      $('veMessages').replaceChildren();
      for (const r of rows) messageRow(r);
      if (!rows.length) messageRow({ sender: 'A', receiver: 'B', message: '' });
      $('veVars').value = $('varsInput').value;
      buildPolicy(p, mode);
      draft.signature = policySignature();
      $('vePolicy').hidden = mode === 'legacy';
      $('vePolicyPreviewBox').hidden = mode === 'legacy';
      $('vePreview').open = false;
      $('veSequence').open = false;
      $('veABPreview').textContent = '';
      $('veJSONPreview').textContent = '';
      error('');
      dlg.showModal();
    } catch (e) {
      $('importFeedback').textContent = e.message;
      $('importFeedback').classList.add('error-text');
    }
  }
  $('veMessages').addEventListener('input', () => {
    if ($('veSequence').open) renderSequence();
  });
  $('veSequence').addEventListener('toggle', () => {
    if ($('veSequence').open) renderSequence();
  });
  $('visualEditorBtn').onclick = open;
  $('veAddMessage').onclick = () => messageRow({ sender: 'A', receiver: 'B', message: '' });
  $('veRefresh').onclick = preview;
  $('vePreview').addEventListener('toggle', () => {
    if ($('vePreview').open) preview();
  });
  $('veCancel').onclick = $('veClose').onclick = () => dlg.close();
  $('visualEditorForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const g = preview();
    if (!g) return;
    $('abText').value = g.raw;
    if (draft.mode !== 'legacy') $('policyText').value = g.policy;
    $('varsInput').value = g.vars;
    $('importFeedback').textContent =
      'Visual draft applied. Review sources and click Build & open model to compile and audit.';
    $('importFeedback').classList.remove('error-text');
    dlg.close();
  });
  dlg.addEventListener('close', () => {
    draft = null;
  });
})(typeof window === 'undefined' ? globalThis : window);
