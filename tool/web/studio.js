'use strict';
(() => {
  const $ = (id) => document.getElementById(id);
  let model = null,
    last = null,
    busy = false,
    dirty = false;
  const clone = (x) => JSON.parse(JSON.stringify(x));
  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function option(v, t) {
    const o = el('option', t);
    o.value = v;
    return o;
  }
  function setStatus(id, text, error = false) {
    $(id).textContent = text;
    $(id).classList.toggle('failed', error);
  }
  function clearResult(text = 'No query has been executed.') {
    last = null;
    $('exportStudio').disabled = true;
    $('studioResult').replaceChildren();
    $('studioResult').hidden = true;
    setStatus('resultStatus', text);
  }
  function controls() {
    const disabled = busy || !model || dirty;
    $('queryFields').disabled = disabled;
    $('editStudio').disabled = disabled;
    $('presetStudio').disabled = busy;
    $('importStudio').disabled = busy;
    for (const e of $('policies').querySelectorAll('input,select')) e.disabled = busy;
    $('applyPolicy').disabled = busy || !dirty;
    $('discardPolicy').disabled = busy || !dirty;
    $('exportStudio').disabled = busy || !last;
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
    if (!r.ok) throw Error(d.error || 'Server error');
    return d;
  }
  async function validate(s) {
    const r = await request('/api/timed-lab', { operation: 'vocabulary', source: s });
    if (r.status !== 'complete') throw Error(r.error || 'Source validation failed');
    return r;
  }
  function syncFormula() {
    $('propertyMeaning').textContent = model?.meta.vocabulary[$('propertyStudio').value] || '';
    const mode = $('modeStudio').value,
      p = 'p' + $('propertyStudio').value,
      a = $('agentStudio').value,
      custom = mode === 'custom';
    $('formulaStudio').readOnly = !custom;
    $('agentLabel').hidden = $('agentStudio').hidden = !['knows', 'gap'].includes(mode);
    if (!custom)
      $('formulaStudio').value =
        mode === 'knows'
          ? `EF(${p} & K[${a}](${p}))`
          : mode === 'gap'
            ? `EF(${p} & ~K[${a}](${p}))`
            : mode === 'everyoneGap'
              ? `EF(E[A,B](${p}) & ~C[A,B](${p}))`
              : `EF(${p})`;
  }
  function scope() {
    const exact = $('scopeStudio').value === 'exact';
    $('cutStudio').hidden = $('cutLabel').hidden = !exact;
    $('scopeHelp').textContent = exact
      ? 'Roots: exactly this many actions. Epistemic alternatives: all reachable worlds up to and including this cut.'
      : 'Roots and epistemic alternatives: all reachable worlds of the declared finite protocol, regardless of a legacy bound stored in the input.';
  }
  function renderPolicies() {
    const n = $('policies');
    n.replaceChildren();
    let p = model.source.key_policy;
    if (typeof p === 'string') p = JSON.parse(p);
    const checks = p.receiver_checks || {};
    for (const [slot, rule] of Object.entries(checks)) {
      const row = el('div', undefined, 'studio-policy');
      row.append(el('strong', 'Session / step ' + slot));
      const l = el('label', 'Receiver check');
      const s = el('select');
      s.dataset.slot = slot;
      s.dataset.kind = 'receiver_checks';
      s.append(
        option('ciphertext_shape', 'Ciphertext structure'),
        option('session_nonce', 'Expected session nonce'),
      );
      s.value = rule;
      l.append(s);
      row.append(l);
      const g = el('div', undefined, 'policy-grid');
      for (const [field, title] of [
        ['receiver_deadlines', 'Deadline'],
        ['received_term_max_age', 'Maximum nonce age'],
      ])
        if (Object.hasOwn(p[field] || {}, slot)) {
          const label = el('label', title),
            i = el('input');
          i.type = 'number';
          i.min = 0;
          i.max = 10000;
          i.step = 1;
          i.value = p[field][slot];
          i.dataset.slot = slot;
          i.dataset.kind = field;
          label.append(i);
          g.append(label);
        }
      row.append(g);
      n.append(row);
    }
    if (!Object.keys(checks).length)
      n.append(
        el(
          'p',
          'No declared receiver checks. Use the visual designer for structural edits.',
          'muted',
        ),
      );
  }
  function install(s, meta, synthesis = null, preferred = null) {
    model = { source: clone(s), meta, synthesis };
    dirty = false;
    $('modelName').textContent = s.name || 'Validated protocol';
    $('modelCounts').textContent =
      `${meta.sessions} session(s) · ${meta.messages_per_session} messages per session · Agents: ${meta.agents.join(', ')}`;
    $('modelHash').textContent = 'Source SHA-256: ' + meta.source_sha256;
    $('modelSummary').hidden = false;
    const seq = $('sequence');
    seq.replaceChildren();
    for (const line of s.ab.split(/\r?\n/)) {
      const m = line.match(/^\s*(\d+\.\s*)?([A-Za-z]+)\s*->\s*([A-Za-z]+)\s*:\s*(.*?)\s*$/);
      if (!m) continue;
      const row = el('div', undefined, 'sequence-row');
      row.append(
        el('small', m[1]?.trim() || String(seq.children.length + 1)),
        el('b', m[2] + ' → ' + m[3]),
        el('code', m[4]),
      );
      seq.append(row);
    }
    const props = $('propertyStudio');
    props.replaceChildren();
    for (const [k, v] of Object.entries(meta.vocabulary)) props.append(option(k, `p${k} · ${v}`));
    props.value =
      Object.entries(meta.vocabulary).find(([, v]) =>
        v.includes('bound suffix completed with foreign payload'),
      )?.[0] || '1';
    $('agentStudio').replaceChildren(
      ...meta.agents.map((a) => option(a, a === 'I' ? 'Intruder I' : a)),
    );
    $('modeStudio').value = 'reach';
    syncFormula();
    if (preferred && preferred === 'EF(p1 & K[B](~K[A](p1)))') {
      $('modeStudio').value = 'custom';
      syncFormula();
      $('formulaStudio').value = preferred;
    }
    $('scopeStudio').value = 'all';
    scope();
    renderPolicies();
    clearResult();
    setStatus('modelStatus', 'Validated source · no security verdict yet.');
    controls();
  }
  async function load(fn) {
    if (busy) return;
    busy = true;
    clearResult('Protocol selection changed; verify again.');
    controls();
    try {
      await fn();
    } catch (e) {
      setStatus('modelStatus', 'Source rejected: ' + e.message, true);
      if (model) {
        $('presetStudio').value = 'custom';
        setStatus('resultStatus', 'Last validated source retained. No query executed.');
      } else {
        $('modelSummary').hidden = true;
      }
    } finally {
      busy = false;
      controls();
    }
  }
  async function loadPreset() {
    await load(async () => {
      const r = await request(
        '/api/timed-lab/preset?name=' + encodeURIComponent($('presetStudio').value),
      );
      if (!r.source) throw Error(r.error || 'Preset unavailable');
      const m = await validate(r.source);
      install(r.source, m, r.synthesis, r.formula);
    });
  }
  $('presetStudio').onchange = loadPreset;
  $('importStudio').onchange = () => {
    const f = $('importStudio').files[0];
    if (!f) return;
    load(async () => {
      if (f.size > 50000) throw Error('Source file exceeds 50 KB');
      const s = JSON.parse(await f.text());
      const m = await validate(s);
      $('presetStudio').value = 'custom';
      install(s, m);
    });
    $('importStudio').value = '';
  };
  $('policies').oninput = () => {
    dirty = true;
    clearResult('Policy changed; validate and apply before verifying.');
    setStatus('modelStatus', 'Uncommitted policy edits.');
    controls();
  };
  $('policies').onchange = $('policies').oninput;
  $('discardPolicy').onclick = () => {
    if (busy || !model) return;
    dirty = false;
    renderPolicies();
    setStatus('modelStatus', 'Policy edits discarded. Last validated source retained.');
    controls();
  };
  $('applyPolicy').onclick = () =>
    load(async () => {
      const s = clone(model.source);
      if (typeof s.key_policy === 'string') s.key_policy = JSON.parse(s.key_policy);
      for (const i of $('policies').querySelectorAll('[data-kind]')) {
        if (!i.value || !i.checkValidity()) throw Error('Invalid policy field');
        s.key_policy[i.dataset.kind][i.dataset.slot] =
          i.tagName === 'SELECT' ? i.value : Number(i.value);
      }
      s.name =
        (model.source.name || 'Protocol').replace(/ · edited policy$/, '') + ' · edited policy';
      const meta = await validate(s);
      $('presetStudio').value = 'custom';
      install(s, meta);
    });
  for (const id of ['propertyStudio', 'modeStudio', 'agentStudio'])
    $(id).onchange = () => {
      syncFormula();
      clearResult('Question changed; verify again.');
    };
  $('formulaStudio').oninput = () => clearResult('Formula changed; verify again.');
  $('scopeStudio').onchange = () => {
    scope();
    clearResult('Scope changed; verify again.');
  };
  $('cutStudio').oninput = () => clearResult('Action cut changed; verify again.');
  function table(headers, rows) {
    const wrap = el('div', undefined, 'table-wrap'),
      t = el('table'),
      h = el('thead'),
      hr = el('tr');
    headers.forEach((x) => hr.append(el('th', x)));
    h.append(hr);
    t.append(h);
    const b = el('tbody');
    for (const row of rows) {
      const tr = el('tr');
      for (const x of row) tr.append(el('td', String(x)));
      b.append(tr);
    }
    t.append(b);
    wrap.append(t);
    return wrap;
  }
  function show(r, depth) {
    const n = $('studioResult');
    n.replaceChildren();
    n.hidden = false;
    const header = el('div', undefined, 'result-head');
    header.append(
      el('span', r.status.toUpperCase(), 'tag ' + r.status),
      el(
        'h3',
        r.status === 'sat'
          ? 'A satisfying execution exists'
          : r.status === 'unsat'
            ? 'No satisfying root in this scope'
            : 'No conclusive verdict',
      ),
    );
    n.append(header);
    const cut =
      depth === null ? 'All reachable worlds' : `Exact cut ${depth}; alternatives 0–${depth}`;
    n.append(el('p', cut + ' · fixed finite source model', 'result-scope'));
    if (r.status === 'unknown') {
      n.append(el('p', r.error || 'The analysis did not complete.'));
      return;
    }
    n.append(
      table(
        ['Reachable worlds in scope', 'Eligible roots', 'Satisfying roots'],
        [[r.worlds, r.roots, r.satisfying_roots]],
      ),
    );
    if (r.status === 'unsat') {
      n.append(
        el(
          'p',
          'UNSAT applies to this formula, model and scope only; it is not an unbounded security proof.',
          'muted',
        ),
      );
      return;
    }
    const w = r.witness,
      root = w?.worlds.find((x) => x.id === w.root);
    if (!root) {
      n.append(el('p', 'No execution witness available.', 'muted'));
      return;
    }
    n.append(
      el('h3', 'Timed execution · ' + root.action_cut + ' actions'),
      table(
        ['Session / message', 'Event', 'Time', 'Guard checks'],
        root.execution.map((e) => [
          `${e.event[0]}:${e.event[1]}`,
          e.event[2] + (e.event[4] ? ' / ' + e.event[4] : ''),
          e.time,
          e.guards.map((g) => `${g.clock}: ${g.age} ${g.operator} ${g.limit}`).join('; ') || '—',
        ]),
      ),
    );
    const d = el('details');
    d.append(
      el('summary', 'Agent observations at the witness'),
      table(
        ['Agent', 'Known terms', 'Private memory'],
        Object.entries(root.observations).map(([a, o]) => [
          a,
          o.terms.join(', '),
          Object.entries(o.decisions)
            .map(([k, v]) => k + ' = ' + v)
            .join('; ') || '—',
        ]),
      ),
    );
    n.append(d);
    const paths = [];
    function visit(t) {
      if (t.path) paths.push(t);
      for (const c of t.children || []) visit(c);
    }
    visit(w.explanation);
    if (paths.length) {
      const d = el('details');
      d.open = true;
      d.append(el('summary', 'Indistinguishable alternatives'));
      for (const p of paths)
        d.append(
          el(
            'p',
            `${p.operator}[${p.group.join(',')}] · ` +
              p.path.map((i) => 'W' + i).join(' → ') +
              (p.links.length
                ? ' · agents ' + p.links.map((l) => l.agents.join(',')).join(' / ')
                : ' (reflexive)'),
          ),
        );
      d.append(el('p', 'Full alternative executions are included in exported evidence.', 'muted'));
      n.append(d);
    }
    if (w.truncated)
      n.append(
        el('p', 'Explanation display cap reached. The finite verdict is unchanged.', 'muted'),
      );
  }
  $('runStudio').onclick = async () => {
    if (busy || dirty || !model) return;
    clearResult();
    busy = true;
    controls();
    setStatus('resultStatus', 'Computing reachable worlds and checking the formula…');
    const s = clone(model.source),
      formula = $('formulaStudio').value,
      depth = $('scopeStudio').value === 'exact' ? Number($('cutStudio').value) : null;
    try {
      if (
        depth !== null &&
        (!$('cutStudio').value || !$('cutStudio').checkValidity() || !Number.isInteger(depth))
      )
        throw Error('Enter an integer cut between 0 and 100');
      const req = { operation: 'query', source: s, formula, depth };
      const r = await request('/api/timed-lab', req);
      if (!['sat', 'unsat', 'unknown'].includes(r.status)) throw Error('Unexpected verdict');
      if (r.status !== 'unknown' && r.source_sha256 !== model.meta.source_sha256)
        throw Error('Source identity mismatch; no verdict');
      show(r, depth);
      last = { request: req, response: r, source_sha256: model.meta.source_sha256 };
      setStatus(
        'resultStatus',
        r.status === 'unknown'
          ? 'UNKNOWN · ' + (r.error || 'No verdict')
          : 'Verification complete · ' + r.status.toUpperCase(),
        r.status === 'unknown',
      );
    } catch (e) {
      setStatus('resultStatus', 'UNKNOWN · ' + e.message, true);
    } finally {
      busy = false;
      controls();
    }
  };
  $('exportStudio').onclick = () => {
    if (!last || busy) return;
    const a = el('a');
    a.href = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            {
              format: 'timesec-protocol-studio-v1',
              tool_version: document.querySelector('meta[name="timesec-version"]')?.content || null,
              ...last,
            },
            null,
            2,
          ) + '\n',
        ],
        { type: 'application/json' },
      ),
    );
    a.download = 'timesec-studio-evidence.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $('editStudio').onclick = () => {
    if (!model || busy || dirty) return;
    try {
      sessionStorage.setItem(
        'timesec-studio-handoff-v1',
        JSON.stringify({
          source: model.source,
          synthesis: model.synthesis,
          formula: $('formulaStudio').value,
          source_sha256: model.meta.source_sha256,
        }),
      );
      location.href = '/timed-lab#graphPanel';
    } catch (e) {
      setStatus('modelStatus', 'Could not open designer: ' + e.message, true);
    }
  };
  loadPreset();
})();
