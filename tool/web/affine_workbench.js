/* Exact affine synthesis. Geometry is drawn in floats only for presentation.
   Point classification and witness construction always use exact server arithmetic. */
window.createAffineWorkbench = function ({
  current,
  state,
  activeScenario,
  eligible,
  builderKey,
  stale,
  request,
}) {
  const $ = (id) => document.getElementById(id),
    el = (tag, text, cls) => {
      const n = document.createElement(tag);
      if (text !== undefined) n.textContent = String(text);
      if (cls) n.className = cls;
      return n;
    },
    opt = (v, t) => {
      const n = el('option', t);
      n.value = v;
      return n;
    };
  const svg = (tag, attrs, text) => {
    const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const queries = () =>
    $('afQueries')
      .value.split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean);
  const goals = () =>
    Object.fromEntries(
      [...$('afGoals').querySelectorAll('select')]
        .map((s, i) => ['q' + (i + 1), s.value])
        .filter(([_, v]) => v),
    );
  const assignments = () => {
    const r = { deadline: {}, max_age: {} };
    for (const s of $('afAssignments').querySelectorAll('select'))
      if (s.value) r[s.dataset.kind][s.dataset.slot] = s.value;
    return r;
  };
  const assigned = () => new Set(Object.values(assignments()).flatMap(Object.values));
  const msg = (s) => ($('afFeedback').textContent = s);
  let busy = false,
    anchor = null,
    policyKey = null,
    policyModel = null,
    goalKey = null,
    last = null,
    pointResult = null,
    slice = null;
  const three = () => $('afDimension').value === '3',
    is3 = () => !!last?.request?.box?.g;
  const endpoint = (req) => (req.box.g === undefined ? '/api/affine' : '/api/polyhedral');
  function updateGoals() {
    const qs = queries(),
      sig = JSON.stringify(qs);
    if (sig === goalKey) return;
    goalKey = sig;
    $('afGoals').replaceChildren();
    qs.slice(0, 8).forEach((q, i) => {
      const row = el('div', undefined, 'ps-goal-row'),
        s = el('select');
      s.setAttribute('aria-label', `Affine required outcome for query ${i + 1}`);
      s.append(opt('', 'Not required'), opt('sat', 'SAT'), opt('unsat', 'UNSAT'));
      s.onchange = refresh;
      row.append(el('code', `Q${i + 1} · ${q}`), s);
      $('afGoals').append(row);
    });
  }
  function refresh() {
    const ready = eligible(),
      key = ready ? builderKey() : null,
      policy = ready ? state.data.kp_experiment.key_policy || {} : {};
    if (anchor !== null && builderKey() !== anchor && !state.loading) {
      $('afQueries').value = '';
      anchor = null;
      msg('Baseline changed. Add formulas from the new model.');
    }
    const fields = [
      ['deadline', 'receiver_deadlines', 'Deadline'],
      ['max_age', 'received_term_max_age', 'Maximum age'],
    ];
    const rows = fields.flatMap(([kind, field, label]) =>
      Object.entries(policy[field] || {}).map(([slot, limit]) => ({ kind, slot, limit, label })),
    );
    // Reset even if two different models have identical numeric threshold maps.
    const sig = JSON.stringify([key, rows, three()]);
    if (sig !== policyKey) {
      const old = assignments(),
        sameModel = policyModel === key;
      policyModel = key;
      policyKey = sig;
      $('afAssignments').replaceChildren();
      for (const r of rows) {
        const l = el('label', `${r.label} · ${r.slot}`),
          s = el('select');
        s.dataset.kind = r.kind;
        s.dataset.slot = r.slot;
        s.setAttribute('aria-label', `${r.label} ${r.slot} assignment`);
        s.append(opt('', `Fixed (${r.limit})`), opt('d', 'Parameter d'), opt('f', 'Parameter f'));
        if (three()) s.append(opt('g', 'Parameter g'));
        if (sameModel && [...s.options].some((o) => o.value === old[r.kind][r.slot]))
          s.value = old[r.kind][r.slot];
        s.onchange = refresh;
        l.append(s);
        $('afAssignments').append(l);
      }
    }
    const supported = rows.length >= (three() ? 3 : 2);
    $('afGMaxLabel').hidden = !three();
    $('afCellCap').max = three() ? 5000 : 1000;
    $('afBaseline').textContent = ready
      ? (state.data.label || current()) + ' · ' + activeScenario().name
      : 'Needs a model imported with intruder delivery choices (see Verify · DBM).';
    $('afAvailability').textContent = supported
      ? `Assign ${three() ? 'd, f and g' : 'both d and f'} to existing checks. Fixed limits retain their original values.`
      : `Requires at least ${three() ? 3 : 2} existing timing checks.`;
    updateGoals();
    for (const s of [
      ...$('afAssignments').querySelectorAll('select'),
      ...$('afGoals').querySelectorAll('select'),
    ])
      s.disabled = busy || !supported;
    for (const id of [
      'afDMax',
      'afFMax',
      'afGMax',
      'afScope',
      'afQueries',
      'afPrefixCap',
      'afCellCap',
      'afTrace',
    ])
      $(id).disabled = busy || !supported;
    $('afDimension').disabled = busy || !ready || rows.length < 2;
    $('afDepth').disabled = busy || !supported || $('afScope').value === 'all';
    $('afClear').disabled = busy || !queries().length;
    $('afAdd').disabled =
      busy || !supported || stale() || !$('dbmFormula').value.trim() || queries().length >= 8;
    $('afRun').disabled =
      busy ||
      !ready ||
      !supported ||
      anchor !== key ||
      assigned().size !== (three() ? 3 : 2) ||
      queries().length < 1 ||
      queries().length > 8 ||
      !Object.keys(goals()).length;
    $('afInspect').disabled = busy || !last?.response?.cells?.length || key !== last.key;
    $('afExport').disabled = busy || !last?.response?.cells?.length;
    for (const id of [
      'afPointD',
      'afPointF',
      'afPointG',
      'afCellSelect',
      'afColour',
      'afQuery',
      'afSliceG',
    ])
      $(id).disabled = busy;
    $('afSliceRun').disabled = busy || !is3() || !last?.response?.cells?.length || key !== last.key;
    if (last && key !== last.key)
      $('afPointFeedback').textContent =
        'Result belongs to an earlier model selection. Rerun synthesis to inspect new points.';
  }
  const number = (s) => {
    const [a, b] = String(s).split('/');
    return Number(a) / (b === undefined ? 1 : Number(b));
  };
  const allCells = () => last?.response?.cells || [];
  const cells = () => (is3() ? slice?.cells || [] : allCells());
  const parent = (c) => (is3() ? allCells().find((x) => x.id === c.id) : c);
  const selected = () => cells().find((c) => c.id === $('afCellSelect').value);
  const queryIndex = () => Number($('afQuery').value || 0);
  const palette = {
    sat: '#004488',
    unsat: '#8a2a3c',
    unknown: '#4a4a4a',
    meets: '#004488',
    violates: '#8a2a3c',
  };
  function cellStatus(c) {
    const p = parent(c);
    return $('afColour').value === 'goal'
      ? p.goals.target
      : p.queries[Number($('afColour').value)].status;
  }
  function legend() {
    const goal = $('afColour').value === 'goal';
    $('afLegend').replaceChildren(
      ...(goal ? ['meets', 'violates', 'unknown'] : ['sat', 'unsat', 'unknown']).map((v) => {
        const s = el('span'),
          i = el('i');
        i.style.background = palette[v];
        s.append(i, document.createTextNode(v.toUpperCase()));
        return s;
      }),
    );
  }
  function map() {
    const host = $('afMap');
    host.replaceChildren();
    if (!cells().length) return;
    legend();
    const W = 650,
      H = 455,
      L = 58,
      T = 22,
      w = 550,
      h = 370,
      D = last.request.box.d,
      F = last.request.box.f;
    const xy = (v) => [L + (w * number(v[0])) / D, T + h * (1 - number(v[1]) / F)];
    const g = svg('svg', {
      viewBox: `0 0 ${W} ${H}`,
      role: 'img',
      'aria-label':
        'Affine cells coloured by selected verdict. Use exact cell menu or rational point inputs for accessible selection.',
    });
    for (let i = 0; i <= 5; i++) {
      const x = L + (w * i) / 5,
        y = T + h - (h * i) / 5;
      g.append(
        svg('line', { x1: x, y1: T, x2: x, y2: T + h, stroke: '#f2f2f2' }),
        svg('line', { x1: L, y1: y, x2: L + w, y2: y, stroke: '#f2f2f2' }),
        svg(
          'text',
          { x, y: T + h + 19, 'text-anchor': 'middle', 'font-size': 11, fill: '#4a4a4a' },
          String((D * i) / 5),
        ),
        svg(
          'text',
          { x: L - 9, y: y + 4, 'text-anchor': 'end', 'font-size': 11, fill: '#4a4a4a' },
          String((F * i) / 5),
        ),
      );
    }
    for (const c of [...cells()].sort((a, b) => b.dimension - a.dimension)) {
      const points = c.closure_vertices.map(xy),
        colour = palette[cellStatus(c)] || palette.unknown;
      let n;
      if (c.dimension === 2)
        n = svg('polygon', {
          points: points.map((p) => p.join(',')).join(' '),
          fill: colour,
          'fill-opacity': '.24',
          stroke: 'none',
        });
      else if (c.dimension === 1)
        n = svg('line', {
          x1: points[0][0],
          y1: points[0][1],
          x2: points[1][0],
          y2: points[1][1],
          stroke: colour,
          'stroke-width': 3,
        });
      else
        n = svg('circle', {
          cx: points[0][0],
          cy: points[0][1],
          r: 3.6,
          fill: colour,
          stroke: '#fff',
          'stroke-width': 0.8,
        });
      n.dataset.cell = c.id;
      if (c.id === $('afCellSelect').value) n.classList.add('selected');
      n.append(
        svg(
          'title',
          {},
          `${c.id} · ${c.dimension}D · ${cellStatus(c).toUpperCase()} · representative (${c.representative.join(', ')})`,
        ),
      );
      n.onclick = () => {
        if (busy) return;
        $('afCellSelect').value = c.id;
        selectCell(true);
      };
      g.append(n);
    }
    g.append(
      svg(
        'text',
        { x: L + w / 2, y: H - 15, 'text-anchor': 'middle', 'font-size': 13, fill: '#4a4a4a' },
        is3() ? `d · section g=${slice.g}` : 'd · first parameter',
      ),
      svg(
        'text',
        {
          x: 14,
          y: T + h / 2,
          'text-anchor': 'middle',
          transform: `rotate(-90 14 ${T + h / 2})`,
          'font-size': 13,
          fill: '#4a4a4a',
        },
        'f · second parameter',
      ),
    );
    host.append(g);
  }
  function details(result, q, coord, kind) {
    const x = result.queries[q],
      head = `${kind} (${coord.join(', ')})\n${x.formula}: ${x.status.toUpperCase()}\nRequired outcomes: ${(result.goals?.target || 'unknown').toUpperCase()}`;
    if (x.status === 'unknown') return head + '\n' + (result.error || 'No verdict');
    const w = x.witness;
    return (
      head +
      `\n${x.satisfying_roots} / ${result.eligible_roots} eligible roots · ${result.worlds} worlds\n` +
      (w
        ? `Witness: ${w.audit}\nAction labels: ${w.actions.join(' → ') || 'initial state'}\nExact delays: ${w.delays.join(', ') || 'none'}${w.trailing_positive_delay ? '\nTrailing positive delay: ' + w.trailing_positive_delay : ''}\n${w.scope}`
        : 'No witness requested or no satisfying root.')
    );
  }
  function selectCell(setPoint) {
    const c = selected();
    if (!c) return;
    const q = queryIndex(),
      p = parent(c);
    $('afCellDetail').textContent =
      `${c.id} · ${c.dimension}D relative interior\nClosure vertices: ${c.closure_vertices.map((v) => '(' + v.join(', ') + ')').join(' ')}\n` +
      (is3()
        ? `Section representative (${c.representative.join(', ')}) · parent dimension ${p.dimension}D\n`
        : '') +
      details(
        p,
        q,
        p.representative,
        is3() ? 'Parent cell representative (witness applies only here)' : 'Cell representative',
      );
    if (setPoint) {
      $('afPointD').value = c.representative[0];
      $('afPointF').value = c.representative[1];
      if (is3()) $('afPointG').value = c.representative[2];
      $('afPointResult').textContent = '';
      $('afPointFeedback').textContent = '';
      pointResult = null;
    }
    map();
  }
  function render(response, req, key, label) {
    last = { request: req, response, key, model_label: label };
    pointResult = null;
    slice = response.slice || null;
    $('afSlicePanel').hidden = !is3();
    $('afPointGLabel').hidden = !is3();
    $('afResultTitle').textContent = is3() ? 'Exact three-parameter cells' : 'Exact affine cells';
    $('afResults').hidden = false;
    $('afComplete').hidden = !response.cells?.length;
    $('afStatus').textContent = response.status.toUpperCase();
    $('afStatus').className = 'status-pill ' + (response.status === 'complete' ? 'sat' : 'unknown');
    const assignmentText = Object.entries(req.assignments)
      .flatMap(([kind, rows]) =>
        Object.entries(rows).map(([slot, param]) => `${kind.replace('_', ' ')} ${slot} = ${param}`),
      )
      .join('; ');
    $('afResultNote').textContent =
      `${label} · ${req.scenario} · ${req.depth_mode === 'all' ? 'All reachable states' : 'Exact k=' + req.depth} · box [0,${req.box.d}] × [0,${req.box.f}]${is3() ? ` × [0,${req.box.g}]` : ''} · ${assignmentText}. Unassigned checks fixed. Point inspection uses this saved request.`;
    if (!response.cells?.length) {
      $('afSummary').textContent = response.error || 'No verdict.';
      return;
    }
    const c = response.certificate,
      g = response.goals.target;
    $('afSummary').textContent =
      `${c.cell_count} exact cells · ${is3() ? `${c.dimension_counts['3']} volumes / ` : ''}${c.dimension_counts['2']} areas / ${c.dimension_counts['1']} segments / ${c.dimension_counts['0']} points · ${g.meets.length} meet the goal · ${g.violates.length} violate · ${g.unknown.length} unknown`;
    $('afColour').replaceChildren(
      opt('goal', 'Required outcomes'),
      ...Object.values(req.queries).map((f, i) => opt(String(i), f)),
    );
    $('afQuery').replaceChildren(...Object.values(req.queries).map((f, i) => opt(String(i), f)));
    if (is3()) applySlice(slice, true);
    else populateCells(true);
  }
  function populateCells(setPoint, selectedId) {
    $('afCellSelect').replaceChildren(
      ...cells().map((c) =>
        opt(c.id, `${c.id} · ${c.dimension}D · (${c.representative.join(', ')})`),
      ),
    );
    $('afCellSelect').value = (
      cells().find((c) => c.id === selectedId) ||
      cells().find((c) => c.dimension === 2) ||
      cells()[0]
    ).id;
    selectCell(setPoint);
  }
  function applySlice(next, setPoint, selectedId) {
    if (!next?.cells?.length || next.cells.some((c) => !allCells().some((p) => p.id === c.id)))
      throw Error('Section does not match saved partition');
    slice = next;
    $('afSliceG').value = next.g;
    const d = next.dimension_counts;
    $('afSliceFeedback').textContent =
      `Exact g=${next.g} · ${next.cell_count} section cells · ${d['2']} areas / ${d['1']} segments / ${d['0']} points · ${next.cells.filter((c) => parent(c).goals.target === 'meets').length} meet the goal in this section`;
    populateCells(setPoint, selectedId);
  }
  async function runSlice() {
    if ($('afSliceRun').disabled) return;
    const saved = last;
    busy = true;
    refresh();
    $('afSliceFeedback').textContent = 'Computing exact section…';
    try {
      const r = await request(endpoint(saved.request), {
        ...saved.request,
        section_g: $('afSliceG').value.trim(),
        expected_baseline: saved.response.baseline,
      });
      if (r.status !== 'complete') throw Error(r.error || 'No section');
      applySlice(r.slice, true);
    } catch (e) {
      $('afSliceFeedback').textContent =
        'UNKNOWN · ' + e.message + ` · previous section g=${slice?.g} retained`;
    } finally {
      busy = false;
      refresh();
    }
  }
  const int = (id, min, max) => {
    const v = $(id).value;
    if (!/^\d+$/.test(v) || Number(v) < min || Number(v) > max)
      throw Error(`Enter an integer between ${min} and ${max}.`);
    return Number(v);
  };
  async function run() {
    if ($('afRun').disabled) return;
    let req;
    try {
      const mode = $('afScope').value;
      req = {
        model: current(),
        scenario: activeScenario().name,
        assignments: assignments(),
        box: {
          d: int('afDMax', 1, 10000),
          f: int('afFMax', 1, 10000),
          ...(three() ? { g: int('afGMax', 1, 10000) } : {}),
        },
        queries: Object.fromEntries(queries().map((q, i) => ['q' + (i + 1), q])),
        goals: { target: goals() },
        depth_mode: mode,
        depth: mode === 'all' ? null : int('afDepth', 0, 40),
        trace: $('afTrace').checked,
        max_prefixes: int('afPrefixCap', 1, 250000),
        max_cells: int('afCellCap', 1, three() ? 5000 : 1000),
      };
    } catch (e) {
      msg(e.message);
      return;
    }
    const key = builderKey(),
      label = state.data.label || current();
    busy = true;
    refresh();
    msg('Eliminating timestamps and constructing exact cells…');
    try {
      const r = await request(endpoint(req), req);
      render(r, req, key, label);
      msg(
        r.status === 'unknown' ? 'Analysis ended without a verdict.' : 'Affine synthesis finished.',
      );
    } catch (e) {
      render({ status: 'unknown', error: e.message }, req, key, label);
      msg('Request failed; no verdict.');
    } finally {
      busy = false;
      refresh();
    }
  }
  async function inspect() {
    if ($('afInspect').disabled) return;
    const saved = last,
      coords = [
        $('afPointD').value.trim(),
        $('afPointF').value.trim(),
        ...(is3() ? [$('afPointG').value.trim()] : []),
      ];
    pointResult = null;
    busy = true;
    refresh();
    $('afPointResult').textContent = '';
    $('afPointFeedback').textContent = 'Computing exact point and witness…';
    try {
      const response = await request(endpoint(saved.request), {
        ...saved.request,
        point: coords,
        expected_baseline: saved.response.baseline,
      });
      pointResult = { coordinates: coords, response };
      if (response.status === 'complete') {
        if (is3()) applySlice(response.slice, false, response.cell.id);
        $('afCellSelect').value = response.cell.id;
        selectCell(false);
        $('afPointResult').textContent =
          `${response.cell.id} · ${response.cell.dimension}D · representative agreement: ${response.representative_agreement}\n` +
          details(response.result, queryIndex(), response.point, 'Selected exact point');
        $('afPointFeedback').textContent = 'Point inspection finished.';
      } else {
        $('afPointResult').textContent = 'UNKNOWN · ' + response.error;
        $('afPointFeedback').textContent = 'No point verdict.';
      }
    } catch (e) {
      $('afPointResult').textContent = 'UNKNOWN · ' + e.message;
      $('afPointFeedback').textContent = 'Point request rejected or failed.';
    } finally {
      busy = false;
      refresh();
    }
  }
  $('afDimension').onchange = () => {
    if (!three() && Number($('afCellCap').value) > 1000) $('afCellCap').value = '1000';
    refresh();
  };
  $('afSliceRun').onclick = runSlice;
  $('afQueries').oninput = () => {
    anchor = eligible() ? builderKey() : null;
    refresh();
  };
  $('afAdd').onclick = () => {
    if ($('afAdd').disabled) return;
    anchor = builderKey();
    $('afQueries').value = [...queries(), $('dbmFormula').value.trim()].join('\n');
    refresh();
  };
  $('afClear').onclick = () => {
    $('afQueries').value = '';
    anchor = null;
    refresh();
  };
  $('afScope').onchange = refresh;
  $('afRun').onclick = run;
  $('afInspect').onclick = inspect;
  $('afCellSelect').onchange = () => selectCell(true);
  $('afColour').onchange = map;
  $('afQuery').onchange = () => {
    selectCell(false);
    if (pointResult?.response?.status === 'complete') {
      const r = pointResult.response;
      $('afPointResult').textContent =
        `${r.cell.id} · ${r.cell.dimension}D · representative agreement: ${r.representative_agreement}\n` +
        details(r.result, queryIndex(), r.point, 'Selected exact point');
    }
  };
  for (const id of ['afPointD', 'afPointF', 'afPointG'])
    $(id).oninput = () => {
      pointResult = null;
      $('afPointResult').textContent = '';
      $('afPointFeedback').textContent = 'Evaluate the new coordinates.';
    };
  $('afExport').onclick = () => {
    if (!last?.response.cells) return;
    const { key, ...data } = last,
      u = URL.createObjectURL(
        new Blob(
          [
            JSON.stringify(
              { ...data, section_evidence: slice, point_evidence: pointResult },
              null,
              2,
            ) + '\n',
          ],
          { type: 'application/json' },
        ),
      );
    const a = el('a');
    a.href = u;
    a.download = is3() ? 'timesec-polyhedral-synthesis.json' : 'timesec-affine-synthesis.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(u), 1000);
  };
  refresh();
  return { refresh };
};
