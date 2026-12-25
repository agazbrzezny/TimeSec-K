/* Explicitly scoped comparison of audited policy variants. No guessed atom maps. */
window.createVariantComparison = function ({
  current,
  state,
  activeScenario,
  eligible,
  builderKey,
  stale,
  request,
}) {
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = String(text);
    if (cls) n.className = cls;
    return n;
  };
  const opt = (value, text) => {
    const n = el('option', text);
    n.value = value;
    return n;
  };
  let busy = false,
    anchor = null,
    last = null,
    candidateChoices = '',
    scenarioVersion = 0;
  const queries = () =>
    $('vcQueries')
      .value.split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean);
  const scope = () => $('vcScope').value;
  const message = (s) => {
    $('vcFeedback').textContent = s;
  };
  function refresh() {
    const ready = eligible();
    const key = ready ? builderKey() : null;
    if (anchor !== null && builderKey() !== anchor && !state.loading) {
      $('vcQueries').value = '';
      anchor = null;
      message('Baseline changed. Add formulas from the new baseline.');
    }
    $('vcBaseline').textContent = ready
      ? (state.data.label || current()) + ' · ' + activeScenario().name
      : 'Needs a baseline imported with intruder delivery choices (see Verify · DBM).';
    const entries = Object.entries(state.projectMeta || {}).filter(
      ([id, m]) => id !== current() && m.kp_experiment?.active_delivery && !m.joint_experiment,
    );
    const signature = JSON.stringify(entries.map(([id, m]) => [id, m.label]));
    if (signature !== candidateChoices) {
      candidateChoices = signature;
      const before = $('vcCandidate').value;
      $('vcCandidate').replaceChildren(
        opt('', 'Choose a compiled variant…'),
        ...entries.map(([id, m]) => opt(id, m.label + ' · ' + id)),
      );
      $('vcCandidate').value = entries.some(([id]) => id === before) ? before : '';
      if ($('vcCandidate').value !== before) loadScenarios();
    }
    for (const id of ['vcCandidate', 'vcScenario', 'vcQueries', 'vcScope', 'vcTrace', 'vcZoneCap'])
      $(id).disabled = busy || !ready;
    $('vcDepth').disabled = busy || !ready || scope() === 'all';
    $('vcAdd').disabled =
      busy || !ready || stale() || !$('dbmFormula').value.trim() || queries().length >= 8;
    $('vcClear').disabled = busy || !ready || !queries().length;
    $('vcRun').disabled =
      busy ||
      !ready ||
      anchor !== key ||
      !$('vcCandidate').value ||
      !$('vcScenario').value ||
      queries().length < 1 ||
      queries().length > 8;
    if (last) {
      $('vcExport').disabled = false;
      $('vcResultNote').textContent =
        'Saved comparison: ' +
        last.labels.join(' vs ') +
        ' · ' +
        (last.request.depth_mode === 'all'
          ? 'All reachable states'
          : 'Exact k=' + last.request.depth) +
        '. Results refer to these original selections.';
    }
  }
  async function loadScenarios() {
    const ver = ++scenarioVersion,
      id = $('vcCandidate').value;
    $('vcScenario').replaceChildren(opt('', 'Select compiled scenario…'));
    refresh();
    if (!id) return;
    try {
      const d = await request('/api/scenarios?model=' + encodeURIComponent(id));
      if (ver !== scenarioVersion || id !== $('vcCandidate').value) return;
      const rows = d.scenarios.filter((s) => s.runnable);
      $('vcScenario').append(...rows.map((s) => opt(s.name, s.label || s.name)));
      if (rows.length === 1) $('vcScenario').value = rows[0].name;
    } catch (e) {
      if (ver === scenarioVersion) message(e.message);
    }
    refresh();
  }
  function show(d, req, labels) {
    last = { request: req, response: d, labels };
    $('vcResults').hidden = false;
    const host = $('vcRows');
    host.replaceChildren();
    $('vcStatus').className =
      'status-pill ' +
      (d.status === 'complete' ? 'sat' : d.status === 'partial' ? 'unknown' : 'unknown');
    $('vcStatus').textContent = d.status.toUpperCase();
    $('vcSummary').textContent =
      d.error ||
      `${d.rows.filter((r) => r.comparison !== 'not_comparable').length} / ${d.rows.length} comparable queries. SAT/UNSAT changes are not automatically security improvements or regressions.`;
    if (!d.rows) return;
    for (const [i, r] of d.rows.entries()) {
      const tr = el('tr');
      tr.append(el('td', i + 1));
      for (const side of ['baseline', 'candidate']) {
        const c = el('td'),
          x = r[side];
        c.append(
          el('code', x.formula || 'No corresponding formula'),
          el(
            'span',
            x.status.toUpperCase(),
            'status-pill ' + (x.status === 'unmapped' ? 'unknown' : x.status),
          ),
        );
        if (x.result)
          c.append(
            el(
              'small',
              `${x.result.satisfying_root_count} / ${x.result.eligible_root_count} eligible roots`,
              'muted',
            ),
          );
        if (x.error) c.append(el('small', x.error, 'muted'));
        tr.append(c);
      }
      const cell = el(
        'td',
        r.comparison === 'not_comparable' ? 'Not comparable' : r.comparison.toUpperCase(),
      );
      const detail = el('details');
      detail.append(el('summary', 'Atom correspondence'));
      for (const m of r.mapping)
        detail.append(
          el(
            'p',
            `${m.baseline} → ${m.candidate || 'UNMAPPED'} · ${m.key?.join(' / ') || 'No supported key'}`,
          ),
        );
      cell.append(detail);
      tr.append(cell);
      host.append(tr);
    }
    $('vcDigests').textContent =
      Object.entries(d.models)
        .map(
          ([k, v]) =>
            `${k}: ${v.model_sha256} · ${v.status === 'complete' ? v.worlds + ' worlds, ' + v.zones + ' zones' : v.error}`,
        )
        .join('\n') +
      '\nShared ground schedule SHA-256: ' +
      d.models.baseline.source_sha256;
  }
  async function run() {
    if ($('vcRun').disabled) return;
    const k = Number($('vcDepth').value),
      cap = Number($('vcZoneCap').value);
    if (
      (scope() === 'exact' &&
        ($('vcDepth').value === '' || !Number.isInteger(k) || k < 0 || k > 40)) ||
      $('vcZoneCap').value === '' ||
      !Number.isInteger(cap) ||
      cap < 1 ||
      cap > 20000
    ) {
      message('Check depth and resource limits.');
      return;
    }
    const req = {
      baseline: { model: current(), scenario: activeScenario().name },
      candidate: { model: $('vcCandidate').value, scenario: $('vcScenario').value },
      queries: queries(),
      depth_mode: scope(),
      depth: scope() === 'exact' ? k : null,
      trace: $('vcTrace').checked,
      max_zones: cap,
    };
    const labels = [
      state.data.label || current(),
      state.projectMeta[req.candidate.model]?.label || req.candidate.model,
    ];
    busy = true;
    refresh();
    message('Auditing both models and checking the formula suite…');
    $('vcDigests').textContent = '';
    try {
      const d = await request('/api/compare', req);
      show(d, req, labels);
      message('Comparison finished.');
    } catch (e) {
      show({ status: 'unknown', error: e.message }, req, labels);
      message('Request failed; no comparison verdict.');
    } finally {
      busy = false;
      refresh();
    }
  }
  $('vcCandidate').onchange = loadScenarios;
  $('vcScenario').onchange = refresh;
  $('vcQueries').oninput = () => {
    anchor = eligible() ? builderKey() : null;
    refresh();
  };
  $('vcAdd').onclick = () => {
    if ($('vcAdd').disabled) return;
    anchor = builderKey();
    $('vcQueries').value = [...queries(), $('dbmFormula').value.trim()].join('\n');
    refresh();
  };
  $('vcClear').onclick = () => {
    $('vcQueries').value = '';
    anchor = null;
    refresh();
  };
  $('vcScope').onchange = refresh;
  $('vcRun').onclick = run;
  $('vcExport').onclick = () => {
    if (!last) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(last, null, 2) + '\n'], { type: 'application/json' }),
    );
    const a = el('a');
    a.href = url;
    a.download = 'timesec-variant-comparison.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  refresh();
  return { refresh };
};
