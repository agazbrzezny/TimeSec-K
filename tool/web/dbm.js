/* Separate exact symbolic verification workspace. The native parser is not used. */
window.createDBMWorkbench = function ({
  current,
  state,
  activeScenario,
  tab,
  request,
  refreshCatalog,
}) {
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = String(text);
    if (cls) e.className = cls;
    return e;
  };
  const put = (id, value) => {
    $(id).textContent = value;
  };
  let busy = false,
    last = null,
    selectedKey = '',
    generated = null,
    comparison = null,
    sweep = null,
    affine = null;
  const scope = () => $('dbmDepthMode').value;
  const modelKey = () => current() + '|' + ($('scenarioSelect').value || '');
  const bindingAtom = () =>
    Object.entries(state.data?.kp_experiment?.properties || {}).find(([key]) =>
      /^A:binding:\d+:\d+:Nonce#1$/.test(key),
    )?.[1];
  const eligible = () =>
    !state.loading &&
    !state.busy &&
    !!state.data?.kp_experiment?.active_delivery &&
    !state.data?.joint_experiment &&
    !!activeScenario()?.runnable &&
    state.model === current();
  /* The symbolic analysis needs a model compiled with intruder delivery choices. */
  const capable = () =>
    !!state.data?.kp_experiment?.active_delivery && !state.data?.joint_experiment;
  const readyModels = () =>
    Object.entries(state.projectMeta || {})
      .filter(([_, m]) => m.kp_experiment?.active_delivery && !m.joint_experiment)
      .sort((x, y) => x[1].label.localeCompare(y[1].label));
  function suggest() {
    const host = $('dbmSuggest');
    host.replaceChildren();
    host.hidden = state.loading || state.busy || state.model !== current() || capable();
    if (host.hidden) return;
    const models = readyModels();
    if (!models.length) {
      const link = el('a', 'guided demonstration');
      link.href = '/demo';
      const note = el('span');
      note.append(
        'No such model is in the library yet. Add the three models of the ',
        link,
        ', or use Import protocol… with the mode "active delivery".',
      );
      const add = el('button', 'Add the demonstration models');
      add.type = 'button';
      add.onclick = async () => {
        add.disabled = true;
        add.textContent = 'Adding…';
        try {
          let first = null;
          for (const k of ['shape', 'nonce', 'timing']) {
            const r = await request('/api/demo-prepare', { case: k });
            first = first || r.model;
          }
          await refreshCatalog(first);
          $('modelSelect').dispatchEvent(new Event('change'));
        } catch (e) {
          put('dbmAvailability', 'The demonstration models could not be added: ' + e.message);
          add.disabled = false;
          add.textContent = 'Add the demonstration models';
        }
      };
      host.append(note, add);
      return;
    }
    host.append(el('span', 'Models it applies to:'));
    for (const [id, m] of models.slice(0, 6)) {
      const b = el('button', m.label);
      b.type = 'button';
      b.onclick = () => {
        $('modelSelect').value = id;
        $('modelSelect').dispatchEvent(new Event('change'));
      };
      host.append(b);
    }
  }
  const builderKey = () => modelKey() + '|' + state.version;
  const stale = () => generated !== null && generated !== builderKey();
  const builder = window.TimeSecFormulaBuilder?.create({
    getContext: () =>
      eligible()
        ? {
            key: builderKey(),
            label: state.data.label || current(),
            properties: state.data.properties,
            agents: Object.keys(state.data.kp_knowledge?.components || {}),
          }
        : null,
    onApply: (formula, key) => {
      generated = key;
      $('dbmFormula').value = formula;
      refresh();
      put(
        'dbmFeedback',
        'Generated from the selected model. Review the scope, then run verification.',
      );
    },
  });
  function refresh() {
    const key = modelKey();
    if (key !== selectedKey) {
      selectedKey = key;
      if (!busy) put('dbmFeedback', '');
    }
    put(
      'dbmModel',
      state.data?.label || state.projectMeta[current()]?.label || current() || 'No model',
    );
    put(
      'dbmAvailability',
      state.loading || state.model !== current()
        ? 'Loading model…'
        : eligible()
          ? 'Ready · fixed KP local-observation semantics'
          : state.busy
            ? 'Waiting for the running verification to finish.'
            : capable()
              ? 'The selected scenario is source-only. Choose a compiled scenario in the Scenario list.'
              : 'Symbolic verification does not apply to this model: it was not imported with intruder delivery choices.',
    );
    suggest();
    put(
      'dbmDepthHelp',
      scope() === 'all'
        ? 'Every reachable location tuple is a possible root and epistemic alternative. This is not a proof for arbitrary numbers of sessions.'
        : 'Roots are at exactly k; epistemic alternatives are all cuts 0…k. A terminal event may not extend to an exact later cut.',
    );
    for (const id of [
      'dbmDepthMode',
      'dbmFormula',
      'dbmCopyFormula',
      'dbmAtom',
      'dbmTrace',
      'dbmZoneCap',
    ])
      $(id).disabled = busy;
    $('dbmDepth').disabled = busy || scope() === 'all';
    $('dbmRun').disabled = busy || !eligible() || stale() || !$('dbmFormula').value.trim();
    $('dbmBuildFormula').disabled = busy || !eligible() || !builder;
    $('dbmCopyFormula').disabled = busy || !eligible();
    $('dbmAtom').disabled = busy || !eligible();
    $('dbmCommonExample').hidden = !bindingAtom();
    $('dbmCommonExample').disabled = busy || !eligible();
    if (last && last.request.model + '|' + last.request.scenario !== key)
      put(
        'dbmFeedback',
        busy
          ? 'Analysis running for previous selection…'
          : 'Displayed result belongs to a different selected model/scenario.',
      );
    comparison?.refresh();
    sweep?.refresh();
    affine?.refresh();
    if (stale())
      put(
        'dbmFeedback',
        'Generated formula belongs to a previous model/scenario. Build a new query or explicitly edit the formula before running.',
      );
  }
  function metric(label, value) {
    const d = el('div', undefined, 'dbm-metric');
    d.append(el('span', label, 'muted'), el('strong', value));
    return d;
  }
  function worldNode(w, idx, total) {
    const n = el('article', undefined, 'dbm-world' + (w.child_holds ? '' : ' dbm-false'));
    n.append(
      el(
        'small',
        idx === 0 ? 'Root world' : idx === total - 1 ? 'Falsifying world' : 'Alternative world',
        'muted',
      ),
      el('strong', 'w' + w.id),
      el('span', w.child_holds ? 'Operand true' : 'Operand false', 'dbm-world-truth'),
    );
    const local = el('dl');
    for (const [a, v] of Object.entries(w.observations)) {
      local.append(el('dt', a), el('dd', 's' + v));
    }
    n.append(local);
    const more = el('details');
    more.append(
      el('summary', 'True propositions'),
      el('p', w.atoms.map((p) => 'p' + p).join(', ') || 'None'),
    );
    n.append(more);
    return n;
  }
  function renderPath(p) {
    const box = el('article', undefined, 'dbm-path');
    box.append(
      el(
        'h3',
        `${p.operator}[${p.group.join(',')}] · ${p.world_path.length - 1} epistemic link(s)`,
      ),
    );
    const graph = el('div', undefined, 'dbm-world-path');
    graph.setAttribute('aria-label', 'Epistemic path, not execution');
    const limit = 30;
    for (let i = 0; i < Math.min(p.worlds.length, limit); i++) {
      if (i) {
        const link = el('div', undefined, 'dbm-edge');
        link.append(el('span', p.equal_observers[i - 1].join(', ')), el('span', '↔'));
        graph.append(link);
      }
      graph.append(worldNode(p.worlds[i], i, p.worlds.length));
    }
    box.append(graph);
    if (p.worlds.length > limit)
      box.append(
        el(
          'p',
          `Showing first ${limit} of ${p.worlds.length} worlds. Full path in JSON export.`,
          'muted',
        ),
      );
    return box;
  }
  function renderTrace(label, w) {
    const box = el('details', undefined, 'dbm-trace');
    box.open = true;
    box.append(el('summary', label + ' · ' + w.audit.status + ' · cut ' + w.native_cut_depth));
    const events = w.audit.events || [];
    const wrap = el('div', undefined, 'table-scroll');
    const t = el('table');
    const h = el('thead'),
      row = el('tr');
    for (const x of ['Cut', 'Elapsed', 'Session / step', 'Action', 'Message'])
      row.append(el('th', x));
    h.append(row);
    t.append(h);
    const b = el('tbody');
    for (const e of events) {
      const r = el('tr');
      for (const x of [
        e.depth,
        e.elapsed,
        `${e.session ?? '—'} / ${e.step ?? '—'}`,
        e.phase ?? e.label,
        e.message ?? '—',
      ])
        r.append(el('td', x ?? '—'));
      b.append(r);
    }
    t.append(b);
    wrap.append(t);
    box.append(wrap);
    if (!events.length) box.append(el('p', 'Initial or time-only endpoint.', 'muted'));
    return box;
  }
  function render(d, req, label) {
    last = { request: req, response: d, model_label: label };
    $('dbmResult').hidden = false;
    const result = d.result,
      info = d.analysis;
    put(
      'dbmResultMeta',
      label +
        ' · ' +
        req.scenario +
        ' · ' +
        (req.depth_mode === 'all' ? 'All reachable states' : 'Exact k=' + req.depth),
    );
    put('dbmResultFormula', req.formula_text);
    const badge = $('dbmStatus');
    badge.className = 'status-pill ' + d.status;
    badge.textContent = d.status.toUpperCase();
    $('dbmMetrics').replaceChildren();
    $('dbmPaths').replaceChildren();
    $('dbmTraces').replaceChildren();
    $('dbmPathPanel').hidden = true;
    $('dbmTracePanel').hidden = true;
    put('dbmDigest', '');
    if (!result) {
      put('dbmMeaning', d.error || 'No verdict.');
      return;
    }
    put(
      'dbmMeaning',
      d.status === 'sat'
        ? 'At least one eligible reachable world satisfies the expression. SAT is not by itself a security attack.'
        : 'No eligible reachable world satisfies the expression in this finite model and selected scope. Not a proof for arbitrary sessions.',
    );
    for (const [k, v] of [
      ['Symbolic zones', info.symbolic_nodes],
      ['Alternative worlds', result.world_count],
      ['Eligible roots', result.eligible_root_count],
      ['Satisfying roots', result.satisfying_root_count],
      ['Exploration', d.timings_s.explore.toFixed(3) + ' s'],
      ['Worker total', d.timings_s.total.toFixed(3) + ' s'],
    ])
      $('dbmMetrics').append(metric(k, v));
    put(
      'dbmDigest',
      'Model SHA-256: ' + info.model_sha256 + ' · compilation audit: ' + info.local_audit.status,
    );
    for (const p of result.epistemic_counterexamples || []) {
      $('dbmPathPanel').hidden = false;
      $('dbmPaths').append(renderPath(p));
    }
    if (result.root_witness) {
      $('dbmTracePanel').hidden = false;
      $('dbmTraces').append(renderTrace('Root execution', result.root_witness));
    }
    for (const p of result.epistemic_counterexamples || [])
      if (p.falsifying_witness) {
        $('dbmTracePanel').hidden = false;
        $('dbmTraces').append(
          renderTrace(`Falsifying alternative w${p.falsifying_world}`, p.falsifying_witness),
        );
      }
  }
  async function run() {
    if (busy || !eligible() || stale()) return;
    const depth = Number($('dbmDepth').value),
      cap = Number($('dbmZoneCap').value);
    if (
      (scope() === 'exact' &&
        (!Number.isInteger(depth) || depth < 0 || depth > 40 || $('dbmDepth').value === '')) ||
      !Number.isInteger(cap) ||
      cap < 1 ||
      cap > 20000
    ) {
      put('dbmFeedback', 'Check cut and resource limits.');
      return;
    }
    const req = {
      model: current(),
      scenario: activeScenario().name,
      formula_text: $('dbmFormula').value.trim(),
      depth_mode: scope(),
      depth: scope() === 'exact' ? depth : null,
      trace: $('dbmTrace').checked,
      max_zones: cap,
    };
    if (!req.formula_text) return;
    const label = $('dbmModel').textContent;
    busy = true;
    refresh();
    put('dbmFeedback', 'Validating model and exploring exact zones…');
    try {
      const d = await request('/api/dbm', req);
      render(d, req, label);
      put(
        'dbmFeedback',
        d.status === 'unknown' ? 'Analysis ended without a verdict.' : 'Analysis complete.',
      );
    } catch (e) {
      render({ status: 'unknown', error: e.message }, req, label);
      put('dbmFeedback', 'Request rejected or failed; no verdict.');
    } finally {
      busy = false;
      refresh();
    }
  }
  $('dbmNative').onclick = () => tab('model');
  $('dbmDepthMode').onchange = refresh;
  $('dbmFormula').oninput = () => {
    generated = null;
    refresh();
  };
  $('dbmBuildFormula').onclick = () => {
    if (!builder || !eligible() || busy) return;
    const error = builder.open();
    if (error) put('dbmFeedback', error);
  };
  $('dbmRun').onclick = run;
  $('dbmCopyFormula').onclick = () => {
    generated = null;
    $('dbmFormula').value = $('typedFormula').value;
    $('dbmDepthMode').value = 'exact';
    $('dbmDepth').value = $('bound').value;
    refresh();
    put('dbmFeedback', 'Copied to exact cut mode. A native within-depth sweep is not copied.');
  };
  $('dbmAtom').onclick = () => {
    generated = null;
    $('dbmFormula').value = `EF(${$('rootAtom').value})`;
    refresh();
  };
  $('dbmCommonExample').onclick = () => {
    generated = null;
    const atom = bindingAtom();
    if (!atom) return;
    $('dbmFormula').value = `EF(E[A,B](${atom}) & ~C[A,B](${atom}))`;
    $('dbmDepthMode').value = 'all';
    refresh();
  };
  $('dbmSave').onclick = () => {
    if (!last) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(last, null, 2) + '\n'], { type: 'application/json' }),
    );
    const a = el('a');
    a.href = url;
    a.download = 'timesec-dbm-result.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  comparison = window.createVariantComparison?.({
    current,
    state,
    activeScenario,
    eligible: () => eligible() && !busy,
    builderKey,
    stale,
    request,
  });
  sweep = window.createParameterSweep?.({
    current,
    state,
    activeScenario,
    eligible: () => eligible() && !busy,
    builderKey,
    stale,
    request,
  });
  affine = window.createAffineWorkbench?.({
    current,
    state,
    activeScenario,
    eligible: () => eligible() && !busy,
    builderKey,
    stale,
    request,
  });
  refresh();
  return { refresh };
};
