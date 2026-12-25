/* Exact per-point sweep or exact homogeneous sign-region synthesis. */
window.createParameterSweep = function ({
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
  const msg = (s) => {
    $('psFeedback').textContent = s;
  };
  const queries = () =>
    $('psQueries')
      .value.split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean);
  const isSynthesis = () => $('psMethod').value === 'synthesis';
  const goal = () =>
    Object.fromEntries(
      [...$('psGoals').querySelectorAll('select')]
        .map((s, i) => ['q' + (i + 1), s.value])
        .filter(([_, v]) => v),
    );
  let busy = false,
    anchor = null,
    last = null,
    signature = '',
    goalSignature = null;
  function axis(id) {
    const raw = $(id)
      .value.split(',')
      .map((x) => x.trim());
    if (raw.length > 5 || raw.some((x) => !/^\d+$/.test(x)))
      throw Error('Use 1–5 comma-separated nonnegative integers per axis.');
    const a = raw.map(Number);
    if (a.some((x, i) => x > 10000 || (i && x <= a[i - 1])))
      throw Error('Axis values must be distinct, ascending and ≤ 10000.');
    return a;
  }
  function refreshGoals() {
    const qs = queries(),
      sig = JSON.stringify(qs);
    if (sig === goalSignature) return;
    goalSignature = sig;
    $('psGoals').replaceChildren();
    qs.slice(0, 8).forEach((q, i) => {
      const row = el('div', undefined, 'ps-goal-row'),
        s = el('select');
      s.setAttribute('aria-label', `Required outcome for query ${i + 1}`);
      s.append(opt('', 'Not required'), opt('sat', 'SAT'), opt('unsat', 'UNSAT'));
      s.onchange = refresh;
      row.append(el('code', `Q${i + 1} · ${q}`), s);
      $('psGoals').append(row);
    });
  }
  function refresh() {
    const ready = eligible(),
      key = ready ? builderKey() : null,
      policy = ready ? state.data.kp_experiment.key_policy || {} : {},
      synth = isSynthesis();
    if (anchor !== null && builderKey() !== anchor && !state.loading) {
      $('psQueries').value = '';
      anchor = null;
      msg('Baseline changed. Add formulas from the new model.');
    }
    const ds = Object.keys(policy.receiver_deadlines || {}),
      fs = Object.keys(policy.received_term_max_age || {}),
      slots = ds.filter((x) => Object.hasOwn(policy.received_term_max_age || {}, x));
    const sig = JSON.stringify(
      slots.map((x) => [x, policy.receiver_deadlines[x], policy.received_term_max_age[x]]),
    );
    if (sig !== signature) {
      signature = sig;
      const prev = $('psSlot').value;
      $('psSlot').replaceChildren(
        opt('', 'Choose a timed slot…'),
        ...slots.map((x) =>
          opt(
            x,
            `${x} · deadline ${policy.receiver_deadlines[x]} / age ${policy.received_term_max_age[x]}`,
          ),
        ),
      );
      $('psSlot').value = slots.includes(prev) ? prev : slots.length === 1 ? slots[0] : '';
    }
    const supported = slots.length > 0 && (!synth || (ds.length === 1 && fs.length === 1));
    $('psBaseline').textContent = ready
      ? (state.data.label || current()) + ' · ' + activeScenario().name
      : 'Needs a model imported with intruder delivery choices (see Verify · DBM).';
    $('psAvailability').textContent = !slots.length
      ? 'Requires a checked slot with both deadline and actual-age limits.'
      : synth && !supported
        ? 'Exact synthesis requires precisely one timed slot with both thresholds.'
        : synth
          ? 'Homogeneous guard template and parameter occurrences will be audited.'
          : 'Both checks configured. Only threshold constants will change.';
    $('psAxes').hidden = synth;
    $('psGoalPanel').hidden = !synth;
    $('psMethodHelp').textContent = synth
      ? 'Covers all nonnegative real d and f in a fixed homogeneous NTA family, including strict boundaries. Integer representatives are independently compiled and audited. No other nonzero fixed guards allowed.'
      : 'Up to 5 distinct ascending integers per axis, 0–10,000. Positive delays; age measured from original generation, not replay injection.';
    $('psRun').textContent = synth ? 'Run exact synthesis' : 'Run parameter sweep';
    $('psMethod').disabled = busy;
    refreshGoals();
    for (const s of $('psGoals').querySelectorAll('select'))
      s.disabled = busy || !ready || !supported;
    for (const id of [
      'psSlot',
      'psDeadlines',
      'psAges',
      'psScope',
      'psQueries',
      'psZoneCap',
      'psTrace',
    ])
      $(id).disabled = busy || !ready || !supported;
    $('psDepth').disabled = busy || !ready || !supported || $('psScope').value === 'all';
    $('psAdd').disabled =
      busy ||
      !ready ||
      !supported ||
      stale() ||
      !$('dbmFormula').value.trim() ||
      queries().length >= 8;
    $('psClear').disabled = busy || !queries().length;
    $('psRun').disabled =
      busy ||
      !ready ||
      !supported ||
      anchor !== key ||
      !$('psSlot').value ||
      queries().length < 1 ||
      queries().length > 8 ||
      (synth && !Object.keys(goal()).length);
    $('psExport').disabled = !last;
  }
  function cellDetail(c, q, synth) {
    const x = c.queries[q],
      rep = synth ? c.representative : { deadline: c.deadline, max_age: c.max_age };
    const header = synth
      ? `${c.condition}\nRepresentative: deadline ${rep.deadline} · maximum age ${rep.max_age}\nRequired outcomes: ${c.goals.target.toUpperCase()}`
      : `Deadline ${rep.deadline} · maximum age ${rep.max_age}`;
    $('psCell').textContent =
      `${header}\n${x.formula}: ${x.status.toUpperCase()}\n${x.error || c.error || `${x.result.satisfying_root_count} / ${x.result.eligible_root_count} eligible roots\n${c.worlds} worlds · ${c.zones} zones\nModel SHA-256: ${c.model_sha256}\n${synth ? 'Typed structural correspondence: ' + c.typed_correspondence : 'Structural correspondence: ' + c.structural_correspondence}\n${x.result.root_witness ? 'Root audit: ' + x.result.root_witness.audit.status : 'No root audit requested or no satisfying root'}`}`;
  }
  function matrix() {
    const h = $('psHead'),
      body = $('psBody');
    h.replaceChildren();
    body.replaceChildren();
    $('psCell').textContent = 'Select a cell to inspect the result.';
    if (!last) return;
    const q = Number($('psFormula').value),
      r = last.request,
      synth = last.method === 'synthesis';
    h.closest('table').classList.toggle('ps-regions', synth);
    if (synth) {
      if (!last.response.regions) return;
      const header = el('tr');
      for (const v of [
        'Exact region',
        'Representative (d, f)',
        'Selected query',
        'Required outcomes',
      ])
        header.append(el('th', v));
      h.append(header);
      for (const c of last.response.regions) {
        const x = c.queries[q],
          tr = el('tr'),
          td = el('td'),
          g = el('td'),
          b = el('button', x.status.toUpperCase(), 'status-pill ' + x.status),
          result = c.goals.target;
        b.type = 'button';
        b.setAttribute('aria-label', `${c.condition}: ${x.status}`);
        b.onclick = () => cellDetail(c, q, true);
        td.append(b);
        g.append(
          el(
            'span',
            result.toUpperCase(),
            'status-pill ' +
              (result === 'meets' ? 'sat' : result === 'violates' ? 'unsat' : 'unknown'),
          ),
        );
        tr.append(
          el('td', c.condition),
          el('td', `(${c.representative.deadline}, ${c.representative.max_age})`),
          td,
          g,
        );
        body.append(tr);
      }
      return;
    }
    if (!last.response.cells) return;
    const row = el('tr');
    row.append(el('th', 'Deadline ↓ / max age →'));
    for (const a of r.ages) row.append(el('th', a));
    h.append(row);
    for (const d of r.deadlines) {
      const tr = el('tr');
      tr.append(el('th', d));
      for (const a of r.ages) {
        const c = last.response.cells.find((c) => c.deadline === d && c.max_age === a);
        const x = c.queries[q];
        const td = el('td');
        const b = el('button', x.status.toUpperCase(), 'status-pill ' + x.status);
        b.type = 'button';
        b.setAttribute('aria-label', `Deadline ${d}, age ${a}: ${x.status}`);
        b.onclick = () => cellDetail(c, q, false);
        td.append(b);
        tr.append(td);
      }
      body.append(tr);
    }
  }
  function show(response, req, label, method) {
    const synth = method === 'synthesis';
    last = { request: req, response, model_label: label, method };
    $('psResults').hidden = false;
    $('psResultTitle').textContent = synth
      ? 'Exact parameter regions'
      : 'Sampled parameter results';
    $('psResultNote').textContent =
      `${label} · slot ${req.slot} · ${req.depth_mode === 'all' ? 'All reachable states' : 'Exact k=' + req.depth}. Results belong to these original selections.`;
    $('psStatus').textContent = response.status.toUpperCase();
    $('psStatus').className = 'status-pill ' + (response.status === 'complete' ? 'sat' : 'unknown');
    $('psSummary').textContent =
      response.error ||
      (synth
        ? `${response.regions.length} exact regions · ${response.goals.target.meets.length} meet the goal · ${response.goals.target.violates.length} violate · ${response.goals.target.unknown.length} unknown · occurrence bounds (${response.certificate.occurrence_bounds.deadline}, ${response.certificate.occurrence_bounds.max_age})`
        : `${response.cells.length} sampled points · ${response.counts.sat} SAT · ${response.counts.unsat} UNSAT · ${response.counts.unknown} UNKNOWN`);
    $('psFormula').replaceChildren(
      ...(synth ? Object.values(req.queries) : req.queries).map((f, i) => opt(String(i), f)),
    );
    $('psResultHelp').textContent = synth
      ? 'Region verdicts apply to the fixed audited guard family. MEETS concerns only your specified query outcomes. Witnesses are for integer representatives, not arbitrary points. Select a query result for evidence.'
      : 'Select a cell for evidence. SAT means existence, not necessarily a vulnerability. No claims between sampled points.';
    $('psExport').textContent = synth ? 'Export synthesis JSON' : 'Export sweep JSON';
    matrix();
  }
  async function run() {
    if ($('psRun').disabled) return;
    const synth = isSynthesis();
    let deadlines, ages;
    if (!synth) {
      try {
        deadlines = axis('psDeadlines');
        ages = axis('psAges');
      } catch (e) {
        msg(e.message);
        return;
      }
    }
    const depth = Number($('psDepth').value),
      max_zones = Number($('psZoneCap').value),
      mode = $('psScope').value;
    if (
      (mode === 'exact' &&
        ($('psDepth').value === '' || !Number.isInteger(depth) || depth < 0 || depth > 40)) ||
      !Number.isInteger(max_zones) ||
      max_zones < 1 ||
      max_zones > 20000
    ) {
      msg('Check cut and resource limit.');
      return;
    }
    const common = {
      model: current(),
      scenario: activeScenario().name,
      slot: $('psSlot').value,
      depth_mode: mode,
      depth: mode === 'all' ? null : depth,
      trace: $('psTrace').checked,
      max_zones,
    };
    const req = synth
      ? {
          ...common,
          queries: Object.fromEntries(queries().map((q, i) => ['q' + (i + 1), q])),
          goals: { target: goal() },
        }
      : { ...common, deadlines, ages, queries: queries() };
    const label = state.data.label || current(),
      method = synth ? 'synthesis' : 'grid';
    busy = true;
    refresh();
    msg(
      synth
        ? 'Auditing template and proving sign-region coverage…'
        : 'Rebuilding and auditing sampled models…',
    );
    try {
      show(await request(synth ? '/api/synthesis' : '/api/sweep', req), req, label, method);
      msg(synth ? 'Synthesis finished.' : 'Sweep finished.');
    } catch (e) {
      show({ status: 'unknown', error: e.message }, req, label, method);
      msg(synth ? 'Synthesis failed; no verdict.' : 'Sweep failed; no verdict.');
    } finally {
      busy = false;
      refresh();
    }
  }
  $('psQueries').oninput = () => {
    anchor = eligible() ? builderKey() : null;
    refresh();
  };
  $('psAdd').onclick = () => {
    if ($('psAdd').disabled) return;
    anchor = builderKey();
    $('psQueries').value = [...queries(), $('dbmFormula').value.trim()].join('\n');
    refresh();
  };
  $('psClear').onclick = () => {
    $('psQueries').value = '';
    anchor = null;
    refresh();
  };
  $('psSlot').onchange = refresh;
  $('psScope').onchange = refresh;
  $('psMethod').onchange = refresh;
  $('psRun').onclick = run;
  $('psFormula').onchange = matrix;
  $('psExport').onclick = () => {
    if (!last) return;
    const u = URL.createObjectURL(
      new Blob([JSON.stringify(last, null, 2) + '\n'], { type: 'application/json' }),
    );
    const a = el('a');
    a.href = u;
    a.download =
      last.method === 'synthesis'
        ? 'timesec-timing-synthesis.json'
        : 'timesec-parameter-sweep.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(u), 1000);
  };
  refresh();
  return { refresh };
};
