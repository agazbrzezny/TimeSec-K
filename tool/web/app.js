(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, cls) => {
    const a = document.createElement(tag);
    if (text !== undefined) a.textContent = String(text);
    if (cls) a.className = cls;
    return a;
  };
  const option = (v, t) => {
    const o = el('option', t);
    o.value = v;
    return o;
  };
  let dbmUI = null;
  const state = {
    config: null,
    model: null,
    data: null,
    scenarios: null,
    busy: false,
    loading: true,
    history: [],
    selectedRun: -1,
    zoom: 1,
    version: 0,
    interpretVersion: 0,
    jsonText: '',
    importBusy: false,
    projectMeta: {},
    typed: false,
  };
  const current = () => $('modelSelect').value;
  const isCatalog = () => current().startsWith('sstis_');
  const isArchive = () => ['test1', 'test2', 'test_le', 'test_big'].includes(current());
  const presetList = [
    ['reach', 'Reachability · EF'],
    ['fail_good', 'Possibility of success from failure · K̄ A'],
    ['good_fail', 'Possibility of failure from success · K̄ A'],
    ['know_good', 'Agent A knows · K A'],
    ['not_know_good', 'Agent A does not know · ¬K A'],
    ['know_b', 'Agent B knows · K B'],
    ['not_know_b', 'Agent B does not know · ¬K B'],
    ['know_i', 'Intruder knows · K I'],
    ['not_know_i', 'Intruder does not know · ¬K I'],
    ['know_s', 'Server knows · K S'],
    ['not_know_s', 'Server does not know · ¬K S'],
    ['everyone', 'Everyone knows · E'],
    ['not_everyone', 'Not everyone knows · ¬E'],
    ['distributed', 'Distributed knowledge · D'],
    ['not_distributed', 'No distributed knowledge · ¬D'],
    ['common', 'Common knowledge · C'],
    ['not_common', 'Not common knowledge · ¬C'],
    ['common_depth1', 'One-round knowledge · C1'],
    ['not_common_depth1', 'Not one-round knowledge · ¬C1'],
    ['common_depth2', 'Two-round knowledge · C2'],
    ['not_common_depth2', 'Not two-round knowledge · ¬C2'],
  ];
  const clockProfiles = new Set(['role_ages', 'minimal_send_age', 'minimal_pair']);
  const presetKeys = Object.fromEntries(presetList);
  const groupText = (g) => g.split('').join(', ');
  const groupMembers = (g) => g.split('');
  async function request(path, body) {
    const r = await fetch(
      path,
      body === undefined
        ? {}
        : {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          },
    );
    const d = await r.json();
    if (!r.ok) {
      const e = Error(d.error || 'Request failed');
      e.enginesMissing = Boolean(d.engines_missing); // not built is a state, not a failure
      throw e;
    }
    return d;
  }
  const text = (id, t) => {
    $(id).textContent = t ?? '';
  };
  function status(message, error = false) {
    text('validationMsg', message);
    $('validationMsg').classList.toggle('error-text', error);
  }
  function pill(node, status, label) {
    node.className = 'status-pill ' + String(status || 'idle').toLowerCase();
    node.textContent = label || String(status || 'Not run').toUpperCase();
  }
  function tab(name) {
    document
      .querySelectorAll('[data-tab]')
      .forEach((x) => x.setAttribute('aria-selected', String(x.dataset.tab === name)));
    document.querySelectorAll('.tab-body').forEach((x) => (x.hidden = x.id !== 'pane-' + name));
    if (name === 'model') drawSelected();
    if (name === 'results') window.scrollTo(0, 0);
    if (name === 'dbm') dbmUI?.refresh();
  }
  document
    .querySelectorAll('[data-tab]')
    .forEach((x) => x.addEventListener('click', () => tab(x.dataset.tab)));
  function activeScenario() {
    return state.scenarios?.scenarios?.find((x) => x.name === $('scenarioSelect').value);
  }
  function canRun() {
    return !!(
      state.config &&
      state.data &&
      !state.loading &&
      !state.busy &&
      activeScenario()?.runnable &&
      $('typedFormula').value.trim()
    );
  }
  function updateClockGrid(auth, disabled) {
    const select = $('quantum'),
      profile = $('profile'),
      available = Array.from(profile.options).some((o) => clockProfiles.has(o.value)),
      clockEnabled = clockProfiles.has(profile.value) && !isArchive();
    select.disabled = disabled || !clockEnabled || auth;
    let help;
    if (disabled) help = 'Available after the current operation finishes.';
    else if (auth) help = 'This event-correspondence query does not use clock observations.';
    else if (isArchive())
      help =
        'Archived fixtures do not expose event-age observations. Load the clock comparison below.';
    else if (!clockEnabled)
      help = available
        ? 'This profile does not observe event ages. In Agent observations, choose a profile with event ages to enable the grid.'
        : 'This model has no event-age observation profile. Load the clock comparison below.';
    else
      help =
        select.value === 'exact'
          ? 'Event ages are observed exactly. Select a positive grid width to compare quantised observations.'
          : 'Grid enabled. Compare exact vs selected grid runs both settings with the same model, formula and bound.';
    text('quantumHelp', help);
    $('clockExampleBtn').disabled = disabled || !state.config;
    const engine = $('engineSelect').value;
    const needsCurated = current() === 'sp2sp' && !state.config?.binaries?.[engine];
    $('clockNativeNote').hidden = !needsCurated;
    text(
      'clockNativeNote',
      needsCurated
        ? 'The curated LF9 case uses a separate native executable. Run bash tool/native/BUILD_NATIVE.sh, then Refresh.'
        : '',
    );
    const host = $('clockGridPreview');
    host.replaceChildren();
    if (!clockEnabled || auth) {
      host.append(el('p', 'No event-age grid is applied to this configuration.', 'muted'));
      return;
    }
    if (select.value === 'exact') {
      host.append(
        el('p', 'Exact observation: 2.1 and 2.8 are distinct ages.', 'clock-grid-example'),
      );
      return;
    }
    const q = { '1/1000000': 0.000001, '1/2': 0.5, '1': 1, '2': 2 }[select.value];
    if (!q) return;
    const fmt = (x) => String(Number(x.toFixed(9)));
    const grid = el('div', undefined, 'clock-grid-bins');
    for (let i = 0; i < 3; i++) {
      const cell = el('div', undefined, 'clock-grid-bin' + (i === 1 ? ' selected' : ''));
      cell.append(
        el('strong', 'Class ' + (i + 1)),
        el('span', '[' + fmt((i + 1) * q) + ', ' + fmt((i + 2) * q) + ')'),
      );
      grid.append(cell);
    }
    host.append(
      grid,
      el(
        'p',
        fmt(2.1 * q) +
          ' and ' +
          fmt(2.8 * q) +
          ' both report class 2; ' +
          fmt(3 * q) +
          ' is on the next class boundary.',
        'clock-grid-example',
      ),
    );
  }
  async function loadClockComparison() {
    if (state.busy || state.loading || !state.config) return;
    if ($('examplesDialog').open) $('examplesDialog').close();
    $('modelSelect').value = 'sp2sp';
    $('engineSelect').value = 'tis';
    await loadModel();
    if (!state.data || current() !== 'sp2sp') return;
    $('formula').value = 'fail_good';
    $('profile').value = 'minimal_send_age';
    $('quantum').value = '1/1000000';
    $('bound').value = '8';
    renderAgents();
    applyPreset();
    $('clockGridDetails').open = true;
    status('Clock experiment loaded. Use Compare exact vs selected grid.');
  }
  function updateControls() {
    const auth = /^EF\(\s*(?:bad_[a-z_]+|complete)_[AB]\s*\)$/i.test(
      $('typedFormula').value.trim(),
    );
    $('atomsPanel').hidden = auth || !isCatalog();
    $('profileNote').textContent = auth
      ? 'Observation profile does not affect this non-epistemic event query.'
      : state.data?.kp_experiment
        ? state.data.kp_knowledge?.decision_observation
          ? 'Declared term sets + own slot verdicts; not full histories.'
          : 'Declared finite closed term sets; not full local histories.'
        : 'Endpoint projections, not full local state.';
    $('targetSettings').hidden = $('formula').value === 'reach';
    $('groupField').hidden = !/^(not_)?(everyone|distributed|common(?:_depth[12])?)$/.test(
      $('formula').value,
    );
    const finiteUnfolding = /common_depth[12]$/.test($('formula').value);
    for (const o of $('groupSelect').options) o.disabled = finiteUnfolding && o.value !== 'AB';
    const modalText = /[&]\s*~?\s*[KEDC]\s*\[/i.test(
      $('typedFormula').value.replace('¬', '~').replace('∧', '&'),
    );
    $('methodPanel').hidden = !(state.data?.kp_experiment && modalText);
    $('methodSelect').disabled = state.loading || state.busy || $('methodPanel').hidden;
    const disabled = state.busy || state.loading;
    [
      'modelSelect',
      'scenarioSelect',
      'engineSelect',
      'formula',
      'groupSelect',
      'typedFormula',
      'profile',
      'quantum',
      'bound',
      'rootAtom',
      'targetAtom',
      'sameAtom',
      'traceOpt',
      'interpretBtn',
      'llmExplainBtn',
      'reloadBtn',
      'importBtn',
      'examplesBtn',
    ].forEach((id) => ($(id).disabled = disabled));
    $('bound').disabled = disabled || !isCatalog();
    $('profile').disabled = disabled || isArchive() || auth;
    updateClockGrid(auth, disabled);
    $('rootAtom').disabled = disabled || !isCatalog() || auth;
    $('targetAtom').disabled = disabled || !isCatalog() || $('sameAtom').checked;
    $('llmExplainBtn').disabled = disabled || !state.config?.llm_available;
    $('llmExplainBtn').title = state.config?.llm_available
      ? 'Optional external explanation of the validated formula and its descriptions'
      : 'Set OPENAI_API_KEY to enable optional LLM explanations';
    $('runBtn').disabled = !canRun();
    $('runTop').disabled = !canRun();
    $('compareBtn').disabled = !canRun() || $('quantum').disabled || $('quantum').value === 'exact';
    const hasDecisions =
      !!state.data?.observers?.role_status && !!state.data?.observers?.role_flags && isCatalog();
    $('compareStatusBtn').hidden = !hasDecisions;
    $('compareStatusHelp').hidden = !hasDecisions;
    $('compareStatusBtn').disabled =
      !canRun() ||
      !hasDecisions ||
      !['role_flags', 'role_status'].includes($('profile').value) ||
      $('quantum').value !== 'exact';
    $('exportBtn').disabled = !state.data || state.busy || state.loading;
    $('traceOpt').disabled = disabled || isArchive();
    $('cloneProject').disabled =
      disabled ||
      !state.data?.source_files?.ab ||
      !!state.data?.replay_experiment ||
      !!state.data?.mixed_experiment ||
      !!state.data?.full_core_experiment ||
      (!!state.data?.kp_experiment && !state.projectMeta[current()]?.user_import);
    const mixed = !!state.data?.mixed_experiment || !!state.data?.full_core_experiment;
    $('compareMixedBtn').hidden = !mixed || auth;
    $('compareMixedBtn').disabled = !mixed || !canRun() || auth;
    const core = !!(state.data?.full_core_experiment || state.data?.kp_experiment);
    const reach = /^EF\(\s*(?:p\d+|(?:bad_[a-z_]+|complete)_[AB])\s*\)$/i.test(
      $('typedFormula').value.trim(),
    );
    $('depthModePanel').hidden = !(core && reach);
    $('withinDepth').disabled = disabled || !core || !reach;
    dbmUI?.refresh();
  }
  function resetSelect(node, entries, value) {
    node.replaceChildren(...entries.map(([v, t]) => option(v, t)));
    if (entries.some((x) => x[0] === value)) node.value = value;
  }
  async function refreshCatalog(selectId) {
    const c = await request('/api/config');
    state.config = c;
    state.projectMeta = c.sstis_models || {};
    const sel = $('modelSelect');
    const prev = selectId || sel.value;
    sel.replaceChildren(option('sp2sp', 'SP2SP · curated LF9 case study'));
    const groups = [
      [
        'Imported · ready for symbolic verification',
        (x) => x.user_import && !!x.kp_experiment?.active_delivery && !x.joint_experiment,
      ],
      [
        'User projects',
        (x) => x.user_import && !(x.kp_experiment?.active_delivery && !x.joint_experiment),
      ],
      [
        'Explicit key ownership · joint-action TIS',
        (x) => !x.user_import && !!x.kp_experiment?.key_policy && !!x.joint_experiment,
      ],
      [
        'Explicit key ownership · singleton actions',
        (x) => !x.user_import && !!x.kp_experiment?.key_policy && !x.joint_experiment,
      ],
      ['NSPKT · joint-action TIS', (x) => !!x.joint_experiment && !x.kp_experiment?.key_policy],
      [
        'NSPKT · finite term knowledge',
        (x) => !!x.kp_experiment && !x.kp_experiment?.key_policy && !x.joint_experiment,
      ],
      ['SP2SP three-message core', (x) => !!x.full_core_experiment],
      ['SP2SP mixed execution experiments', (x) => !!x.mixed_experiment],
      ['SP2SP replay experiments', (x) => !!x.replay_experiment],
      [
        'SSTIS timing experiments',
        (x) =>
          x.derived_scenario &&
          !x.user_import &&
          !x.replay_experiment &&
          !x.mixed_experiment &&
          !x.full_core_experiment &&
          !x.kp_experiment,
      ],
      ['SSTIS reference library', (x) => !x.user_import && !x.derived_scenario],
    ];
    for (const [label, pred] of groups) {
      const g = el('optgroup');
      g.label = label;
      for (const [id, m] of Object.entries(state.projectMeta)
        .filter(([_, v]) => pred(v))
        .sort((a, b) => a[1].label.localeCompare(b[1].label)))
        g.append(option(id, m.label));
      if (g.children.length) sel.append(g);
    }
    const g = el('optgroup');
    g.label = 'Archived BMC automata tests';
    for (const id of ['test1', 'test2', 'test_le', 'test_big'])
      g.append(option(id, c.models[id] || id));
    sel.append(g);
    sel.value = Object.hasOwn(c.models, prev) ? prev : 'sp2sp';
    const ok = Boolean(
      c.binaries?.tis && c.binaries?.tiis && c.archive_binaries?.tis && c.archive_binaries?.tiis,
    );
    $('healthDot').className = ok ? 'ok' : 'idle';
    text('healthTitle', ok ? 'Native engines ready' : 'Native engines not built');
    text(
      'connectionNote',
      ok
        ? 'Local service · native C++ / Z3'
        : 'Native engines not built: run make native, then Refresh · Verify · DBM works without them',
    );
    return c;
  }
  function updateEngineNote() {
    const e = $('engineSelect').value;
    const notes = {
      tis: 'Native timed joint-action encoding.',
      tiis: 'Native timed interleaved-action encoding.',
      sstis: 'Validated split-step model + TIS backend (profile).',
      sstiis: 'Validated split-step model + TIIS backend (profile).',
    };
    text(
      'engineNote',
      state.projectMeta[current()]?.joint_experiment
        ? 'Joint-event bundles expand to simultaneous original actions; TIS/SSTIS only.'
        : notes[e],
    );
  }
  function scenarioChanged() {
    const s = activeScenario();
    text(
      'scenarioHint',
      s
        ? s.runnable
          ? 'Compiled model · bounded queries'
          : s.compiled_model
            ? 'Compiled separately · open timing model'
            : 'Source only · not compiled for verification'
        : 'No scenario',
    );
    $('scenarioViewBtn').hidden = !(s && !s.runnable);
    $('openCompiledBtn').hidden = !s?.compiled_model;
    $('openCompiledBtn').disabled = state.busy || state.loading;
    text('scenarioDetail', s?.notes || 'No source interpretation.');
    text(
      'scenarioPreview',
      s?.overrides?.length
        ? JSON.stringify(s.overrides, null, 2)
        : s
          ? 'No declared step overrides.'
          : 'No scenario.',
    );
    if (s && !s.runnable)
      status(
        s.compiled_model
          ? 'Open the separately compiled timing model to verify this scenario.'
          : 'This scenario is source-only. The reference model will not be substituted.',
        !s.compiled_model,
      );
    else if (!state.busy && !state.loading)
      status('Ready. Validate the formula or run verification.');
    updateControls();
  }
  function setPresets() {
    resetSelect(
      $('groupSelect'),
      (state.data?.kp_experiment
        ? [
            'AB',
            'A',
            'B',
            'I',
            'AI',
            'BI',
            'ABI',
            'S',
            'AS',
            'BS',
            'IS',
            'ABS',
            'AIS',
            'BIS',
            'ABIS',
          ].filter((g) =>
            groupMembers(g).every((a) => Object.hasOwn(state.data.kp_knowledge.components, a)),
          )
        : ['AB', 'A', 'B']
      ).map((g) => [g, groupText(g)]),
      'AB',
    );
    $('methodSelect').value = 'auto';
    const allowed = presetList
      .filter(([key]) => !['know_i', 'not_know_i'].includes(key) || !!state.data?.kp_experiment)
      .filter(
        ([key]) =>
          !['know_s', 'not_know_s'].includes(key) || !!state.data?.kp_knowledge?.components?.S,
      )
      .filter(([key]) =>
        isCatalog()
          ? !['fail_good', 'good_fail'].includes(key)
          : isArchive()
            ? true
            : ![
                'reach',
                'common_depth1',
                'not_common_depth1',
                'common_depth2',
                'not_common_depth2',
              ].includes(key),
      );
    resetSelect($('formula'), allowed, isCatalog() || isArchive() ? 'reach' : 'fail_good');
    $('atomsPanel').hidden = !isCatalog();
  }
  function setAtoms() {
    const rows = state.data?.properties || [];
    const entries = rows.map((r) => [r.atom, `${r.atom} · ${r.description}`]);
    const root =
      state.data?.scenario_target?.rejected_atom || state.projectMeta[current()]?.predicate || 'p1';
    resetSelect($('rootAtom'), entries, root);
    resetSelect($('targetAtom'), entries, root);
    $('sameAtom').checked = true;
    renderProperties();
  }
  function setProfiles() {
    const profiles = isCatalog()
      ? state.config.sstis_profiles
      : isArchive()
        ? { archived_components: 'Components 0/1 (fixture observers)' }
        : state.config.profiles;
    const available = isCatalog()
      ? Object.entries(profiles || {}).filter(
          ([id]) =>
            state.projectMeta[current()]?.profile_names?.includes(id) ||
            Object.hasOwn(state.data?.observers || {}, id),
        )
      : Object.entries(profiles || {});
    resetSelect(
      $('profile'),
      available,
      isCatalog()
        ? available.some(([id]) => id === 'role_status')
          ? 'role_status'
          : 'role_flags'
        : isArchive()
          ? 'archived_components'
          : 'minimal_send_age',
    );
    $('quantum').value = 'exact';
  }
  function makeFormula() {
    const k = $('formula').value;
    if (/common_depth[12]$/.test(k)) $('groupSelect').value = 'AB';
    const group = groupMembers($('groupSelect').value).join(',');
    let root = isCatalog() ? $('rootAtom').value || 'p1' : isArchive() ? 'p1' : 'p62';
    let target = isCatalog()
      ? $('sameAtom').checked
        ? root
        : $('targetAtom').value || root
      : isArchive()
        ? 'p1'
        : 'p61';
    if (k === 'reach') return `EF(${root})`;
    if (k === 'good_fail' && !isArchive()) {
      root = 'p61';
      target = 'p62';
    }
    if (k === 'fail_good' || k === 'good_fail') return `EF(${root} & Kbar[A](${target}))`;
    let op = '',
      member = group;
    const neg = k.startsWith('not_') ? '~' : '';
    const bare = k.replace(/^not_/, '');
    if (['know_good', 'know_b', 'know_i', 'know_s'].includes(bare)) {
      op = 'K';
      member = bare === 'know_s' ? 'S' : bare === 'know_i' ? 'I' : bare === 'know_b' ? 'B' : 'A';
    } else
      op = {
        everyone: 'E',
        distributed: 'D',
        common: 'C',
        common_depth1: 'C1',
        common_depth2: 'C2',
      }[bare];
    return `EF(${root} & ${neg}${op}[${member}](${target}))`;
  }
  function applyPreset() {
    if (!state.data) return;
    state.typed = false;
    state.lastParsed = null;
    if ($('sameAtom').checked) $('targetAtom').value = $('rootAtom').value;
    $('typedFormula').value = makeFormula();
    $('llmText').hidden = true;
    updateControls();
    validateFormula(false).catch(() => {});
  }
  async function validateFormula(llm = false) {
    const seq = ++state.interpretVersion;
    const raw = $('typedFormula').value.trim();
    const model = current(),
      profile = $('profile').value;
    if (!raw) {
      text('formulaFeedback', 'Enter a formula.');
      return null;
    }
    text('formulaFeedback', llm ? 'Requesting optional LLM explanation…' : 'Validating…');
    $('formulaFeedback').classList.remove('error-text');
    try {
      const d = await request(llm ? '/api/explain' : '/api/interpret', {
        model,
        profile,
        formula_text: raw,
      });
      if (
        seq !== state.interpretVersion ||
        current() !== model ||
        $('typedFormula').value.trim() !== raw
      )
        return null;
      state.lastParsed = d;
      renderAgents();
      text('formulaPreview', d.formula);
      text(
        'englishExplanation',
        !$('depthModePanel').hidden && $('withinDepth').checked
          ? d.english.replace('at its checked endpoint', 'at some checked depth from 0 to k') +
              ' The reachability sweep checks individual native depths until SAT or complete UNSAT.'
          : d.english,
      );
      text('formulaFeedback', 'Valid · ' + d.warning);
      if (llm) {
        text('llmText', 'LLM explanation (not part of verification): ' + d.llm_english);
        $('llmText').hidden = false;
      }
      return d;
    } catch (e) {
      if (seq === state.interpretVersion) {
        text('formulaFeedback', e.message);
        $('formulaFeedback').classList.add('error-text');
        text('formulaPreview', raw);
        text('englishExplanation', 'No validated interpretation. The solver has not been run.');
        $('llmText').hidden = true;
      }
      return null;
    }
  }
  function modelDescription(d) {
    const m = state.projectMeta[current()];
    text(
      'projectType',
      m?.user_import
        ? 'Local project'
        : isCatalog()
          ? 'SSTIS-derived model'
          : isArchive()
            ? 'Archived automata fixture'
            : 'Curated timed protocol',
    );
    text('projectName', d.label);
    text(
      'projectSummary',
      `${d.total_automata} automata · ${m?.sessions ?? (isArchive() ? 'fixture' : 'curated')} ${m ? 'modeled sessions' : ''} · ${d.source}`,
    );
    text(
      'modelHint',
      m
        ? `${m.sessions} sessions · ${m.scenarios} source scenarios. ${m.timed ? 'Explicit lifetime assumptions.' : ''}`
        : isArchive()
          ? 'Regression fixture, not a security protocol.'
          : 'Curated success/failure outcome monitors; fixed k=8.',
    );
    const note = m?.review_detail || m?.source_warning || '';
    $('reviewNote').hidden = !note;
    text('reviewNote', note);
  }
  async function loadModel({ preserve = false } = {}) {
    const seq = ++state.version;
    const model = current();
    state.loading = true;
    state.data = null;
    state.scenarios = null;
    state.interpretVersion++;
    updateControls();
    text('automatonGraph', 'Loading model specification…');
    text('automatonScope', 'Static model specification.');
    text('formulaPreview', '—');
    text('englishExplanation', 'Waiting for model.');
    pill($('resultPill'), 'idle', 'Not run');
    status('Loading model and scenarios…');
    if (!isCatalog() && ['sstis', 'sstiis'].includes($('engineSelect').value))
      $('engineSelect').value = 'tis';
    const joint = state.projectMeta[model]?.joint_experiment;
    if (joint && ['tiis', 'sstiis'].includes($('engineSelect').value))
      $('engineSelect').value = 'sstis';
    for (const o of $('engineSelect').options)
      o.disabled =
        (['sstis', 'sstiis'].includes(o.value) && !isCatalog()) ||
        (!!joint && ['tiis', 'sstiis'].includes(o.value));
    updateEngineNote();
    try {
      const [d, s] = await Promise.all([
        request(
          '/api/model?model=' +
            encodeURIComponent(model) +
            '&engine=' +
            encodeURIComponent($('engineSelect').value),
        ),
        request('/api/scenarios?model=' + encodeURIComponent(model)),
      ]);
      if (seq !== state.version) return;
      state.model = model;
      state.data = d;
      state.scenarios = s;
      state.lastParsed = null;
      resetSelect(
        $('scenarioSelect'),
        s.scenarios.map((x) => [
          x.name,
          x.label +
            (x.runnable ? '' : x.compiled_model ? ' · compiled separately' : ' · source only'),
        ]),
        s.selected,
      );
      if (!preserve) {
        setPresets();
        setProfiles();
        setAtoms();
        $('bound').max = state.projectMeta[model]?.kp_experiment?.key_policy?.binding_relays
          ? 40
          : state.projectMeta[model]?.full_core_experiment ||
              state.projectMeta[model]?.kp_experiment
            ? 24
            : state.projectMeta[model]?.replay_experiment ||
                state.projectMeta[model]?.mixed_experiment
              ? 16
              : 12;
        $('withinDepth').checked = !!state.projectMeta[model]?.kp_experiment;
        $('bound').value = isCatalog()
          ? state.projectMeta[model]?.bound || 2
          : isArchive()
            ? model === 'test_big'
              ? 4
              : 2
            : 8;
        $('groupSelect').value = 'AB';
        $('traceOpt').checked = !isArchive();
      } else {
        renderProperties();
      }
      modelDescription(d);
      populateAutomata();
      renderProtocol();
      renderAgents();
      renderOutcomes();
      renderReplay();
      renderMixed();
      renderCore();
      renderAuthentication();
      renderKP();
      state.loading = false;
      scenarioChanged();
      if (!preserve) applyPreset();
      else await validateFormula(false);
      updateControls();
    } catch (e) {
      if (seq !== state.version) return;
      state.loading = false;
      state.data = null;
      status(e.message, true);
      text('automatonGraph', 'Model unavailable: ' + e.message);
      updateControls();
    }
  }
  function kind(a) {
    return /Finite term-knowledge product/i.test(a.name)
      ? 'message'
      : /REPLAY_STORE|RESPONSE_POLICY|LOCAL_RESPONSE_DECISION/.test(a.name)
        ? 'replay'
        : a.type === 'execution'
          ? 'execution'
          : a.name.includes('SSTIS_ROLE_OBSERVER')
            ? 'event'
            : a.name.includes('SSTIS_RECEIVER_STATUS')
              ? 'outcome'
              : /K\(|Message-acquisition/i.test(a.name)
                ? 'message'
                : 'other';
  }
  function populateAutomata() {
    const filter = $('componentFilter').value;
    const rows = (state.data?.automata || []).filter((a) => filter === 'all' || kind(a) === filter);
    resetSelect(
      $('automatonSelect'),
      rows.map((a) => [
        String(a.id),
        `#${a.id} · ${a.name.replace('SSTIS_ROLE_OBSERVER', 'Role-event monitor').replace('SSTIS_RECEIVER_STATUS', 'Freshness-outcome monitor')}`,
      ]),
      String(rows.find((a) => kind(a) === 'execution')?.id || rows[0]?.id || ''),
    );
    text('automataCount', `${state.data?.total_automata || 0} components`);
    state.zoom = 1;
    drawSelected();
  }
  const NS = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs = {}, value) {
    const x = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => x.setAttribute(k, String(v)));
    if (value !== undefined) x.textContent = value;
    return x;
  }
  function drawActiveDeliveryGraph(a, host, tbody) {
    const active = state.data?.kp_experiment?.active_delivery;
    if (!active || a.type !== 'execution') return false;
    const branches = active.branches.filter((b) => b.component === a.id - 1);
    if (!branches.length) return false;
    const decisions = (active.decisions || []).filter((d) => d.component === a.id - 1),
      checked = decisions.length > 0,
      byDelivery = new Map(decisions.map((d) => [d.delivery_label, d]));
    const hasAge = decisions.some((d) => d.received_age),
      timed = hasAge || decisions.some((d) => d.deadline),
      steps = state.projectMeta[current()].steps,
      gap = checked ? 184 : 118,
      top = 76,
      x = (n) => 54 + n * gap,
      last = 2 * steps;
    const bindingPaths = (active.binding_paths || []).filter(
      (r) => r.component === a.id - 1 && !r.match,
    );
    const width = Math.max(
        x(last) + 100,
        ...branches.map(
          (b) =>
            x(2 * b.step - 1) +
            (hasAge ? 660 : timed ? 560 : checked ? 480 : 252) +
            (bindingPaths.length ? 420 * bindingPaths.length : 0),
        ),
      ),
      height =
        (hasAge ? 250 : timed ? 230 : checked ? 130 : 145) +
        branches.length * (hasAge ? 200 : timed ? 140 : checked ? 120 : 106);
    host.style.height = Math.min(620, Math.ceil(height * state.zoom) + 16) + 'px';
    const g = svg('svg', {
      viewBox: `0 0 ${width} ${height}`,
      width: width * state.zoom,
      height: height * state.zoom,
      role: 'img',
      'aria-label': checked
        ? 'Active delivery automaton with receiver decisions'
        : 'Active delivery automaton: direct reference path and declared alternatives',
    });
    const defs = svg('defs');
    for (const [id, color] of [
      ['refArrow', '#4a4a4a'],
      ['branchArrow', '#6b4e00'],
      ['acceptArrow', '#004488'],
      ['rejectArrow', '#4a4a4a'],
      ['wrongArrow', '#8a2a3c'],
    ]) {
      const m = svg('marker', {
        id,
        viewBox: '0 0 10 10',
        refX: 9,
        refY: 5,
        markerWidth: 6,
        markerHeight: 6,
        orient: 'auto',
      });
      m.append(svg('path', { d: 'M0 0L10 5L0 10Z', fill: color }));
      defs.append(m);
    }
    g.append(defs);
    const points = new Map(),
      unused = new Set(a.unreachable_locations || []);
    for (let i = 0; i <= last; i++) points.set(i, { x: x(i), y: top, kind: 'reference' });
    const branchLabels = new Set(
      branches.filter((b) => b.kind === 'inject').map((b) => b.deliver_label),
    );
    for (const d of decisions)
      if (!branchLabels.has(d.delivery_label))
        points.set(d.receipt_location, {
          x: x(2 * d.step - 1) + gap / 2,
          y: top,
          kind: 'receipt',
          caption: 'Receipt',
        });
    branches.forEach((b, i) => {
      const xx = x(2 * b.step - 1),
        yy = hasAge
          ? 250 + i * 200
          : timed
            ? 236 + i * 140
            : checked
              ? 142 + i * 120
              : 154 + i * 106;
      if (b.kind === 'drop')
        points.set(b.location, { x: xx + 98, y: yy, kind: 'drop', caption: 'Suppressed' });
      else {
        points.set(b.transit_location, { x: xx + 82, y: yy, kind: 'inject', caption: 'I SEND' });
        const d = byDelivery.get(b.deliver_label);
        if (d) {
          points.set(d.receipt_location, {
            x: xx + 202,
            y: yy,
            kind: 'receipt',
            caption: 'Receipt',
          });
          if (!d.match) {
            points.set(d.accepted_location, {
              x: xx + (hasAge ? 470 : 344),
              y: yy - (hasAge ? 64 : 22),
              kind: 'accept',
              caption: 'Wrong accepted',
            });
            points.set(d.rejected_location, {
              x: xx + (hasAge ? 470 : 344),
              y: hasAge ? yy : yy + 44,
              kind: 'reject',
              caption: 'Content rejection',
            });
          }
        } else if (!b.match)
          points.set(b.delivery_location, {
            x: xx + 198,
            y: yy,
            kind: 'unmatched',
            caption: 'Raw mismatch',
          });
      }
    });
    if (timed)
      for (const d of decisions) {
        if (d.timeout_location == null) continue;
        const p = points.get(d.receipt_location);
        if (!p) continue;
        const direct = !branchLabels.has(d.delivery_label);
        points.set(d.timeout_location, {
          x: p.x + (direct ? 58 : d.match ? 142 : 268),
          y: p.y + (direct ? 94 : 0),
          kind: 'reject',
          caption: 'Late rejection',
        });
      }
    if (hasAge)
      for (const d of decisions) {
        if (d.age_reject_location == null) continue;
        const p = points.get(d.receipt_location);
        if (!p) continue;
        const direct = !branchLabels.has(d.delivery_label);
        points.set(d.age_reject_location, {
          x: p.x + (direct ? 192 : 268),
          y: p.y + (direct ? 94 : 70),
          kind: 'reject',
          caption: 'Payload age rejection',
        });
      }
    for (const r of bindingPaths) {
      const p = points.get(r.accepted_location);
      if (!p) continue;
      p.caption = 'Bound ' + r.bound_value + ' · ' + r.receiver;
      points.set(r.transit_location, {
        x: p.x + 166,
        y: p.y,
        kind: 'bound',
        caption: 'Bound SEND',
      });
      points.set(r.completion_location, {
        x: p.x + 332,
        y: p.y,
        kind: 'bound',
        caption: 'Bound delivered',
      });
    }
    if (hasAge) {
      const incident = new Set(a.transitions.flatMap((t) => [t.from, t.to]));
      for (const [id, p] of points)
        if (p.kind !== 'reference' && !incident.has(id)) points.delete(id);
    }
    g.append(
      svg(
        'text',
        { x: 18, y: 23, 'font-size': 11, 'font-weight': 650, fill: '#4a4a4a' },
        checked ? 'REFERENCE PATH — RECEIPT BEFORE DECISION' : 'REFERENCE PATH — DIRECT DELIVERY',
      ),
    );
    const ds = new Map(decisions.map((d) => [d.decision_label, d]));
    for (const d of decisions)
      if (d.timeout_label != null)
        ds.set(d.timeout_label, { ...d, outcome: 'reject', timeout: true });
    for (const d of decisions)
      if (d.age_reject_label != null)
        ds.set(d.age_reject_label, { ...d, outcome: 'reject', ageReject: true });
    const verdictText = (d) =>
      d.ageReject
        ? 'REJECT · age'
        : d.received_age
          ? d.timeout
            ? 'REJECT · deadline'
            : d.outcome === 'accept'
              ? 'ACCEPT · age OK'
              : d.outcome.toUpperCase()
          : d.outcome.toUpperCase() +
            (d.deadline
              ? d.timeout
                ? ' > ' + d.deadline.limit
                : d.outcome === 'accept'
                  ? ' ≤ ' + d.deadline.limit
                  : ''
              : '');
    for (const t of a.transitions) {
      const p = points.get(t.from),
        q = points.get(t.to);
      if (!p || !q) continue;
      const decision = ds.get(t.label),
        alt = p.kind !== 'reference' || q.kind !== 'reference';
      let d, lx, ly;
      let color = decision
          ? decision.outcome === 'accept'
            ? decision.match
              ? '#004488'
              : '#8a2a3c'
            : '#4a4a4a'
          : alt
            ? '#6b4e00'
            : '#4a4a4a',
        arrow = decision
          ? decision.outcome === 'accept'
            ? decision.match
              ? 'acceptArrow'
              : 'wrongArrow'
            : 'rejectArrow'
          : alt
            ? 'branchArrow'
            : 'refArrow';
      if (p.y === q.y) {
        d = `M ${p.x + 20} ${p.y} H ${q.x - 22}`;
        lx = (p.x + q.x) / 2;
        ly = p.y - (timed && decision && p.y === top ? 29 : 9);
      } else if (q.kind === 'accept' || q.kind === 'reject') {
        d = `M ${p.x + 20} ${p.y} Q ${(p.x + q.x) / 2} ${q.y} ${q.x - 22} ${q.y}`;
        lx = (p.x + q.x) / 2;
        ly = (p.y + q.y) / 2 + (q.y > p.y ? 13 : -13);
      } else if (p.y < q.y) {
        d = `M ${p.x} ${p.y + 21} V ${q.y} H ${q.x - 22}`;
        lx = q.x - 43;
        ly = q.y - 9;
      } else {
        const bend = Math.max(p.x + 40, q.x + 36);
        d = `M ${p.x + 20} ${p.y} H ${bend} V ${q.y + 29} H ${q.x + 29} L ${q.x + 15} ${q.y + 15}`;
        lx = bend + 12;
        ly = p.y - (timed && decision ? 31 : 9);
      }
      const path = svg('path', {
        d,
        fill: 'none',
        stroke: color,
        'stroke-width': 1.5,
        'marker-end': `url(#${arrow})`,
      });
      path.append(
        svg(
          'title',
          {},
          `s${t.from} → s${t.to}, L${t.label}: ${decision ? verdictText(decision) + ' · ' + (t.details || 'no guard') : t.details || 'no guard'}`,
        ),
      );
      g.append(
        path,
        svg(
          'text',
          { x: lx, y: ly, 'text-anchor': 'middle', 'font-size': 10, fill: color },
          'L' + t.label + (decision && !hasAge ? ' ' + verdictText(decision) : ''),
        ),
      );
    }
    for (const [id, p] of points) {
      const ref = p.kind === 'reference',
        dead = unused.has(id);
      const fill = ref
        ? id === 0
          ? '#f2f2f2'
          : id === last
            ? '#d5e0ec'
            : '#fff'
        : p.kind === 'accept'
          ? '#f4e3e7'
          : p.kind === 'reject'
            ? '#f2f2f2'
            : p.kind === 'inject' || p.kind === 'receipt'
              ? '#f8edcf'
              : '#f4e3e7';
      const stroke = ref
        ? '#4a4a4a'
        : p.kind === 'accept'
          ? '#8a2a3c'
          : p.kind === 'reject'
            ? '#4a4a4a'
            : '#6b4e00';
      g.append(
        svg('circle', {
          cx: p.x,
          cy: p.y,
          r: 20,
          fill,
          stroke,
          'stroke-width': 1.5,
          ...(dead ? { 'stroke-dasharray': '4 3', opacity: 0.65 } : {}),
        }),
        svg(
          'text',
          { x: p.x, y: p.y + 4, 'text-anchor': 'middle', 'font-size': 12, fill: '#000' },
          's' + id,
        ),
      );
      const cap =
        p.caption ||
        (id === last ? 'Complete' : id % 2 ? 'In transit' : id === 0 ? 'Initial' : 'Delivered');
      g.append(
        svg(
          'text',
          { x: p.x, y: p.y + 34, 'text-anchor': 'middle', 'font-size': 9, fill: stroke },
          cap + (dead ? ' (unused)' : ''),
        ),
      );
    }
    host.append(g);
    for (const t of a.transitions) {
      const row = el('tr');
      for (const v of [
        's' + t.from,
        's' + t.to,
        'L' + t.label,
        ds.has(t.label)
          ? verdictText(ds.get(t.label)) + (t.details ? ' · ' + t.details : '')
          : t.details || '—',
      ])
        row.append(el('td', v));
      tbody.append(row);
    }
    text(
      'automatonScope',
      `${a.name} · reference path + ${branches.length} delivery alternatives${checked ? ' + receiver decisions' : ''}`,
    );
    text(
      'graphNote',
      bindingPaths.length
        ? 'Accepted values continue through explicit bound SEND and DELIVER nodes. The successor message and local binding are listed in the KP panel. Timing guards, if configured, are checked before binding. Scroll or zoom to see all branches.'
        : hasAge
          ? 'Idealised payload age is measured from the actual fresh atom’s original generation, never from replay injection. ACCEPT also requires any configured response deadline. Deadline rejection takes priority; see the transition table for exact guards. Clock values and provenance are not local observations. Unused isolated outcomes are omitted from this diagram; scroll or zoom to inspect every branch.'
          : timed
            ? 'Receiver clocks reset at challenge SEND. ACCEPT requires age ≤ limit; late REJECT requires age > limit. The diagram shows declared transitions, not guaranteed reachability.'
            : checked
              ? 'Receipt and decision are separate actions. Dashed outcomes have no incoming execution edge under this declared rule. Wrong accepted terms end this ground run; no later substitution.'
              : 'Branches are declared choices, not necessarily reachable. I SEND is enabled only by finite term derivability. Raw mismatch is a modeled terminal observation, not an authentication verdict.',
    );
    return true;
  }
  function drawSelected() {
    const a = state.data?.automata?.find((a) => String(a.id) === $('automatonSelect').value);
    const host = $('automatonGraph');
    const tbody = $('automatonTransitions');
    host.replaceChildren();
    host.style.height = '';
    tbody.replaceChildren();
    if (!a) {
      host.append(el('p', 'No component of this type.', 'muted'));
      return;
    }
    if (drawActiveDeliveryGraph(a, host, tbody)) return;
    const loc = a.locations || [],
      tr = a.transitions || [],
      unused = new Set(a.unreachable_locations || []);
    const height = 210,
      width = Math.max(300, loc.length * 105 + 24);
    const xs = new Map(loc.map((n, i) => [n, 64 + i * 105]));
    const g = svg('svg', {
      viewBox: `0 0 ${width} ${height}`,
      width: width * state.zoom,
      height: height * state.zoom,
      role: 'img',
      'aria-label': `Automaton ${a.id}, ${loc.length} locations and ${tr.length} transitions`,
    });
    const defs = svg('defs');
    const mk = svg('marker', {
      id: 'arrow',
      viewBox: '0 0 10 10',
      refX: 9,
      refY: 5,
      markerWidth: 6,
      markerHeight: 6,
      orient: 'auto',
    });
    mk.append(svg('path', { d: 'M0 0L10 5L0 10Z', fill: '#4a4a4a' }));
    defs.append(mk);
    g.append(defs);
    const edgeGroups = new Map();
    for (const t of tr) {
      const key = t.from + ':' + t.to;
      if (!edgeGroups.has(key)) edgeGroups.set(key, []);
      edgeGroups.get(key).push(t);
    }
    for (const edges of edgeGroups.values()) {
      const t = edges[0];
      if (!xs.has(t.from) || !xs.has(t.to)) continue;
      const x = xs.get(t.from),
        y = xs.get(t.to);
      let path,
        tx = (x + y) / 2,
        ty;
      if (x === y) {
        path = `M${x - 13} 88 C${x - 47} 24 ${x + 47} 24 ${x + 13} 88`;
        ty = 39;
      } else if (x < y) {
        const lift = Math.min(74, Math.max(14, (y - x) * 0.12));
        path = `M${x + 19} 102 Q${tx} ${102 - lift} ${y - 19} 102`;
        ty = 92 - lift / 2;
      } else {
        const lift = Math.min(65, Math.max(20, (x - y) * 0.12));
        path = `M${x - 19} 121 Q${tx} ${121 + lift} ${y + 19} 121`;
        ty = 137 + lift / 2;
      }
      const edge = svg('path', {
        d: path,
        fill: 'none',
        stroke: '#4a4a4a',
        'stroke-width': 1.5,
        'marker-end': 'url(#arrow)',
      });
      edge.append(
        svg(
          'title',
          {},
          edges.map((v) => `s${v.from} → s${v.to}, L${v.label}: ${v.details}`).join('\n'),
        ),
      );
      g.append(edge);
      const labs = [...new Set(edges.map((v) => 'L' + v.label))].join(', ');
      g.append(
        svg(
          'text',
          { x: tx, y: ty, fill: '#4a4a4a', 'font-size': 10, 'text-anchor': 'middle' },
          labs.length > 28 ? labs.slice(0, 25) + '…' : labs,
        ),
      );
    }
    for (const [i, n] of loc.entries()) {
      const x = xs.get(n);
      if (i === 0) {
        g.append(
          svg('path', {
            d: `M${x - 45} 112 H${x - 21}`,
            stroke: '#4a4a4a',
            'stroke-width': 1.5,
            'marker-end': 'url(#arrow)',
          }),
        );
      }
      const c = svg('circle', {
        cx: x,
        cy: 112,
        r: 20,
        fill: i === 0 ? '#f2f2f2' : '#fff',
        stroke: unused.has(n) ? '#ddaa33' : '#4a4a4a',
        'stroke-width': 1.5,
        ...(unused.has(n) ? { 'stroke-dasharray': '4 3' } : {}),
      });
      g.append(
        c,
        svg('text', { x, y: 116, 'text-anchor': 'middle', 'font-size': 12, fill: '#000' }, 's' + n),
      );
      if (unused.has(n))
        g.append(
          svg(
            'text',
            { x, y: 145, 'text-anchor': 'middle', 'font-size': 9, fill: '#6b4e00' },
            (a.reserved_fail_locations || []).includes(n) ? 'unused FAIL' : 'unreachable',
          ),
        );
    }
    host.append(g);
    for (const t of tr) {
      const row = el('tr');
      for (const v of ['s' + t.from, 's' + t.to, 'L' + t.label, t.details || '—'])
        row.append(el('td', v));
      tbody.append(row);
    }
    text(
      'automatonScope',
      `${a.name.replace('SSTIS_ROLE_OBSERVER', 'Role-event monitor').replace('SSTIS_RECEIVER_STATUS', 'Freshness-outcome monitor')} · ${loc.length} locations · ${tr.length} declared transitions`,
    );
    text(
      'graphNote',
      `${unused.size ? unused.size + ' structurally unreachable location(s); any unused FAIL placeholder is retained from the source. ' : ''}All declared transitions are in the table; parallel edges are grouped in the diagram. Source graph, not a solver trace.`,
    );
  }
  function fitGraph() {
    const g = $('automatonGraph').querySelector('svg');
    if (!g) return;
    const w = Number(g.getAttribute('viewBox').split(' ')[2]);
    state.zoom = Math.min(1.35, Math.max(0.25, ($('automatonGraph').clientWidth - 8) / w));
    drawSelected();
  }
  function renderProtocol() {
    const d = state.data;
    const tbody = $('protocolMessages');
    tbody.replaceChildren();
    for (const m of d.messages || []) {
      const row = el('tr');
      [m.session, m.step, m.edge, m.message, m.delay].forEach((v) => row.append(el('td', v)));
      tbody.append(row);
    }
    text(
      'protocolMessageNote',
      d.messages?.length
        ? d.kp_experiment?.active_delivery?.binding_paths
          ? 'Reference message steps. Actual substituted successor messages are shown in the KP binding panel and witness.'
          : 'Generated message steps from the selected compiled model.'
        : 'No .protoc message list for this fixture or curated export.',
    );
    text('abSource', d.source_files?.ab || 'No Alice–Bob source available for this model.');
    text('jsonSource', d.source_files?.interpretations || 'No interpretation JSON available.');
    $('saveAB').disabled = !d.source_files?.ab;
    $('saveJSON').disabled = !d.source_files?.interpretations;
  }
  function renderAgents() {
    renderKPLocal();
    text(
      'agentAudit',
      state.data?.observation_audit?.checked
        ? state.data.observation_audit.scope
        : 'Observation maps remain declared endpoint projections; full local-state adequacy not established.',
    );
    const holder = $('agentViews');
    holder.replaceChildren();
    let obs = state.data?.observers?.[$('profile').value];
    if (!obs) {
      text(
        'observerMap',
        isArchive()
          ? 'A: 0\nB: 1\nG: 0 1 (illustrative fixtures)'
          : 'For the curated model, run verification to see the actual observer map in Results.',
      );
      return;
    }
    const parsedGroup = state.lastParsed?.group;
    const group = parsedGroup || $('groupSelect').value;
    const maps = {};
    for (const line of obs.split('\n')) {
      const m = line.match(/^([ABIS]):\s*([^|]*)(?:\| ages\s*(.*))?$/);
      if (m)
        maps[m[1]] = {
          comps: m[2].trim().split(/\s+/).filter(Boolean).map(Number),
          ages: (m[3] || '').trim().split(/\s+/).filter(Boolean),
        };
    }
    const members = groupMembers(group);
    if (members.every((x) => maps[x])) {
      const comps = [...new Set(members.flatMap((x) => maps[x].comps))].sort((a, b) => a - b);
      const ages = [...new Set(members.flatMap((x) => maps[x].ages))].sort();
      obs =
        obs
          .split('\n')
          .filter((l) => !l.startsWith('G:'))
          .join('\n')
          .trimEnd() +
        '\nG: ' +
        comps.join(' ') +
        (ages.length ? ' | ages ' + ages.join(' ') : '') +
        '\n';
    }
    text('observerMap', obs);
    for (const line of obs.split('\n')) {
      const m = line.match(/^([A-Z]):\s*([^|]*)(?:\| ages\s*(.*))?$/);
      if (!m) continue;
      const ds = el('details', undefined, 'agent-group');
      ds.open = m[1] === 'A' || m[1] === 'B';
      const cs = m[2].trim().split(/\s+/).filter(Boolean).map(Number);
      ds.append(
        el(
          'summary',
          `${m[1] === 'G' ? `Pooled group ${groupText(group)}` : `Agent ${m[1]}`} · ${cs.length} components${m[3] ? ' + event ages' : ''}`,
        ),
      );
      const ul = el('ul');
      for (const i of cs) {
        const a = state.data.automata[i];
        const li = el(
          'li',
          `#${i + 1} · ${a?.name.replace('SSTIS_ROLE_OBSERVER', 'Role-event monitor').replace('SSTIS_RECEIVER_STATUS', 'Freshness-outcome monitor') || 'Component'}`,
        );
        if (a) {
          const b = el('button', 'View', 'text-btn');
          b.style.marginLeft = '7px';
          b.addEventListener('click', () => {
            $('componentFilter').value = 'all';
            populateAutomata();
            $('automatonSelect').value = String(a.id);
            tab('model');
            drawSelected();
          });
          li.append(b);
        }
        ul.append(li);
      }
      if (m[3]) ul.append(el('li', 'Age annotations: ' + m[3]));
      ds.append(ul);
      holder.append(ds);
    }
  }
  function renderOutcomes() {
    const rows = state.data?.outcomes || [];
    const host = $('outcomeRows');
    host.replaceChildren();
    $('outcomePanel').hidden = !rows.length;
    if (!rows.length) return;
    const t = state.data.scenario_target;
    text(
      'outcomeConstraint',
      t
        ? `Selected scenario: session ${t.session}, step ${t.step}, ${t.term}; only deliveries satisfying ${t.constraint} are allowed at that event. A successful freshness branch is retained as a disabled alternative.`
        : 'Unrestricted timing control. Both the passed and rejected branch may be reachable. Use role_status to observe local freshness decisions.',
    );
    for (const o of rows) {
      const tr = el('tr');
      tr.append(
        el('td', `${o.session} / ${o.step}`),
        el('td', o.receiver),
        el('td', `${o.guard.clock} ${o.guard.good_operator} ${o.guard.threshold}`),
      );
      const actions = el('td');
      for (const [field, title] of [
        ['pending_atom', 'Pending'],
        ['accepted_atom', 'Passed'],
        ['rejected_atom', 'Rejected'],
      ]) {
        const b = el('button', `${title} · ${o[field]}`);
        b.addEventListener('click', () => {
          if (state.busy || state.loading) return;
          $('formula').value = 'reach';
          $('rootAtom').value = o[field];
          $('sameAtom').checked = true;
          applyPreset();
          status(`Property ${o[field]} loaded. Run verification.`);
        });
        actions.append(b);
      }
      tr.append(actions);
      host.append(tr);
    }
  }
  function renderMixed() {
    const r = state.data?.mixed_experiment;
    $('mixedPanel').hidden = !r;
    const detail = $('mixedDetails'),
      buttons = $('mixedProperties');
    detail.replaceChildren();
    buttons.replaceChildren();
    if (!r) return;
    text(
      'mixedPolicy',
      r.policy === 'freshness_only'
        ? 'Response policy: age only. Both matching and wrong-session fresh responses can be accepted.'
        : 'Response policy: freshness and expected challenge identity. Wrong-session fresh responses are rejected.',
    );
    for (const [a, b] of [
      ['Honest response', r.honest_message],
      ['Replay response', r.replayed_message],
      ['Expected challenge', r.expected_challenge],
      ['Replay challenge', r.replay_challenge],
      [
        'Causal constraint',
        'Session-1 ciphertext must be captured before the replay branch can send.',
      ],
      [
        'Observation abstraction',
        'Local progress and decision; optional decrypted challenge comparison. No raw message identities or clock readings in these projections.',
      ],
    ]) {
      const tr = el('tr');
      tr.append(el('th', a), el('td', b));
      detail.append(tr);
    }
    for (const [key, label] of [
      ['matched_accept_atom', 'Matching acceptance'],
      ['mismatched_accept_atom', 'Wrong-session acceptance'],
      ['binding_reject_atom', 'Binding rejection'],
      ['stale_reject_atom', 'Stale rejection'],
    ]) {
      const b = el('button', label + ' · ' + r.properties[key]);
      b.addEventListener('click', () => {
        if (state.busy || state.loading) return;
        $('formula').value = 'reach';
        $('rootAtom').value = r.properties[key];
        $('sameAtom').checked = true;
        applyPreset();
      });
      buttons.append(b);
    }
  }
  function renderReplay() {
    const r = state.data?.replay_experiment;
    $('replayPanel').hidden = !r;
    const detail = $('replayDetails'),
      buttons = $('replayProperties');
    detail.replaceChildren();
    buttons.replaceChildren();
    if (!r) return;
    text(
      'replayPolicy',
      r.policy === 'freshness_only'
        ? 'Response policy: checks the age of the received challenge only.'
        : 'Response policy: checks both age and the expected session challenge.',
    );
    for (const [a, b] of [
      ['Source ciphertext', r.source_message],
      ['Received ciphertext', r.actual_message],
      ['Expected response', r.expected_message],
      ['Actual challenge', r.actual_challenge],
      ['Expected challenge', r.expected_challenge],
      ['Observation scope', r.observation_scope],
      [
        'Attacker constraint',
        r.gate
          ? 'Capture at session 1 step 2 SEND before replay at session 2 step 2 SEND. Exact opaque copy; no reset of the old age clock.'
          : 'Honest control; no replay action.',
      ],
    ]) {
      const tr = el('tr');
      tr.append(el('th', a), el('td', b));
      detail.append(tr);
    }
    const globalRow = el('div', undefined, 'replay-button-row');
    const localRow = el('div', undefined, 'replay-button-row');
    buttons.append(
      el('div', 'Global analysis predicates', 'replay-group-label'),
      globalRow,
      el('div', 'Local decision predicates', 'replay-group-label'),
      localRow,
    );
    for (const [key, label] of [
      ['matched_accept_atom', 'Matching accept'],
      ['mismatched_accept_atom', 'Wrong-session accept'],
      ['stale_reject_atom', 'Stale reject'],
      ['binding_reject_atom', 'Binding reject'],
    ]) {
      const atom = r.properties[key],
        b = el('button', label + ' · ' + atom);
      b.addEventListener('click', () => {
        if (state.busy || state.loading) return;
        $('formula').value = 'reach';
        $('rootAtom').value = atom;
        $('sameAtom').checked = true;
        applyPreset();
        status('Response policy property loaded. Run verification.');
      });
      globalRow.append(b);
    }
    for (const [key, label] of [
      ['accept_atom', 'Local acceptance'],
      ['stale_reject_atom', 'Local stale rejection'],
      ['binding_reject_atom', 'Local binding rejection'],
    ]) {
      const atom = r.local_decision_properties[key],
        b = el('button', label + ' · ' + atom);
      b.addEventListener('click', () => {
        if (state.busy || state.loading) return;
        $('formula').value = 'reach';
        $('rootAtom').value = atom;
        $('sameAtom').checked = true;
        applyPreset();
        status('Local decision property loaded. Run verification.');
      });
      localRow.append(b);
    }
  }
  function renderProperties() {
    const rows = state.data?.properties || [],
      filter = $('propertyFilter').value.toLowerCase();
    const tb = $('propertyRows');
    tb.replaceChildren();
    for (const r of rows.filter(
      (x) => !filter || `${x.atom} ${x.description}`.toLowerCase().includes(filter),
    )) {
      const row = el('tr');
      const a = el('td');
      a.append(el('code', r.atom));
      row.append(
        a,
        el('td', r.locations.map((l) => `#${l.component}: s${l.location}`).join(', ')),
        el('td', r.description),
      );
      const actions = el('td');
      for (const [id, label] of [
        ['rootAtom', 'Root'],
        ['targetAtom', 'Target'],
      ]) {
        const b = el('button', label);
        b.disabled = state.busy;
        b.addEventListener('click', () => {
          if (state.busy) return;
          $(id).value = r.atom;
          if (id === 'targetAtom') $('sameAtom').checked = false;
          applyPreset();
        });
        actions.append(b);
      }
      row.append(actions);
      tb.append(row);
    }
    if (!rows.length) {
      const r = el('tr'),
        td = el(
          'td',
          'This model uses curated formula templates; no general proposition editor.',
          'muted',
        );
      td.colSpan = 4;
      r.append(td);
      tb.append(r);
    }
  }
  function options() {
    const payload = {
      model: current(),
      scenario: $('scenarioSelect').value,
      engine: $('engineSelect').value,
      profile: $('profile').value,
      quantum: $('quantum').value,
      formula_text: $('typedFormula').value.trim(),
      trace: $('traceOpt').checked && !isArchive(),
    };
    if (isCatalog()) payload.bound = Number($('bound').value);
    if (!$('depthModePanel').hidden)
      payload.depth_mode = $('withinDepth').checked ? 'within' : 'exact';
    if (!$('methodPanel').hidden) payload.analysis_method = $('methodSelect').value;
    return payload;
  }
  function saveRun(payload, result, err, notBuilt) {
    const row = {
      configuration: { ...payload },
      result: result || {
        status: notBuilt ? 'not built' : 'error',
        formula: payload.formula_text,
        interpretation: err,
      },
      model: state.data?.label || payload.model,
      at: new Date().toISOString(),
      model_sha256: state.data?.model_sha256 || null,
      source_files: state.data?.source_files || {},
      import_settings: state.projectMeta[payload.model]?.import_settings || null,
    };
    state.history.unshift(row);
    if (state.history.length > 40) state.history.pop();
    state.selectedRun = 0;
    renderResults();
    return row;
  }
  async function perform(compare = false) {
    if (!canRun()) return;
    const payload = options();
    state.busy = true;
    updateControls();
    pill($('resultPill'), 'running', 'Validating');
    status('Validating formula…');
    const validated = await validateFormula(false);
    if (!validated) {
      state.busy = false;
      updateControls();
      pill($('resultPill'), 'error', 'Invalid formula');
      status('Correct the formula before running.', true);
      return;
    }
    tab('results');
    try {
      const variants =
        compare === 'mixed'
          ? [
              {
                ...payload,
                profile: state.data?.full_core_experiment ? 'core_decision' : 'mixed_decision',
                quantum: 'exact',
              },
              {
                ...payload,
                profile: state.data?.full_core_experiment ? 'core_decoded' : 'mixed_decoded',
                quantum: 'exact',
              },
            ]
          : compare === 'status'
            ? [
                { ...payload, profile: 'role_flags', quantum: 'exact' },
                { ...payload, profile: 'role_status', quantum: 'exact' },
              ]
            : compare
              ? [{ ...payload, quantum: 'exact' }, { ...payload }]
              : [payload];
      for (const q of variants) {
        pill($('resultPill'), 'running', 'Running');
        status(
          `Running ${q.engine.toUpperCase()} / ${q.profile} / ${q.quantum}… Solver may return UNKNOWN.`,
        );
        try {
          const result = await request('/api/run', q);
          saveRun(q, result);
          pill($('resultPill'), result.status);
          status(`${result.status.toUpperCase()} · ${result.elapsed_s ?? '—'} s. Inspect Results.`);
        } catch (e) {
          saveRun(q, null, e.message, e.enginesMissing);
          pill(
            $('resultPill'),
            e.enginesMissing ? 'idle' : 'error',
            e.enginesMissing ? 'Engines not built' : 'Run failed',
          );
          status(e.message, !e.enginesMissing);
        }
      }
    } finally {
      state.busy = false;
      updateControls();
    }
  }
  function renderResults() {
    text('resultCount', state.history.length);
    const holder = $('resultList');
    holder.replaceChildren();
    if (!state.history.length) {
      holder.append(el('p', 'No runs yet.', 'muted'));
      $('resultDetail').hidden = true;
      return;
    }
    state.history.forEach((row, i) => {
      const r = row.result;
      const b = el('button', undefined, 'run-row' + (i === state.selectedRun ? ' active' : ''));
      const status = el('span');
      pill(status, r.status);
      const mid = el('div');
      mid.append(
        el('code', r.formula || row.configuration.formula_text),
        el(
          'span',
          `${row.model} · ${row.configuration.engine.toUpperCase()} · k=${r.bound ?? row.configuration.bound ?? 'fixed'} · ${row.configuration.profile} · ${row.configuration.quantum}`,
          'muted',
        ),
      );
      b.append(status, mid, el('span', r.elapsed_s != null ? `${r.elapsed_s}s` : '—', 'muted'));
      b.addEventListener('click', () => {
        state.selectedRun = i;
        renderResults();
      });
      holder.append(b);
    });
    const row = state.history[state.selectedRun];
    if (!row) {
      $('resultDetail').hidden = true;
      return;
    }
    const r = row.result;
    $('resultDetail').hidden = false;
    text('runTitle', row.model);
    text(
      'runMeta',
      `${row.configuration.engine.toUpperCase()} · k=${r.bound ?? row.configuration.bound ?? 'fixed'} · ${row.configuration.profile} · ${row.configuration.quantum} · ${new Date(row.at).toLocaleTimeString()}`,
    );
    pill(
      $('runStatus'),
      r.status,
      r.status === 'sat' && r.authentication?.property?.kind !== 'completion' && r.authentication
        ? 'SAT · violation'
        : undefined,
    );
    text('resultFormula', r.formula || row.configuration.formula_text);
    text('resultMeaning', r.interpretation || 'No solver verdict.');
    text('resultScope', r.query_scope || r.source_coverage || '');
    text(
      'resultEvidence',
      `Model SHA-256: ${row.model_sha256 || '—'}\nSMT SHA-256: ${r.smt_sha256 || '—'}\n${r.observer_map || ''}`,
    );
    const links = $('artifactLinks');
    links.replaceChildren();
    if (r.artifact) {
      for (const [kind, label] of [
        ['smt', r.exact_finite_modal ? 'Transition SMT-LIB (depth k)' : 'SMT-LIB'],
        [
          'solver',
          r.exact_finite_modal
            ? 'Complete quotient / relation report'
            : 'Solver output / closure report',
        ],
        ['generator', 'Generator log'],
        ['observers', 'Observer map'],
        ['formula', r.exact_finite_modal ? 'Modal query' : 'Native formula'],
      ]) {
        const a = el('a', label);
        a.href = `/api/artifact/${kind}/${r.artifact}`;
        a.target = '_blank';
        a.rel = 'noopener';
        links.append(a);
      }
    }
    renderWitness(row);
  }
  function noncePair(value) {
    return String(value).replace(/^a(\d+)_b(\d+)$/, 'RND_A#$1, RND_B#$2');
  }
  function renderFiniteRelation(box, r) {
    const v = r.finite_relation;
    if (!v) return;
    box.append(
      el('h3', 'Exact finite epistemic relation'),
      el(
        'p',
        `${r.finite_world_classes} reachable observation classes, all cuts 0–${r.bound}. Root at k: ${v.root_proposition}; target: ${v.proposition}. Native C++ evaluation independently checked by a relation matrix. Operator truth is shown before any outer negation.`,
        'muted',
      ),
    );
    if (v.witness_path.length) {
      box.append(
        el(
          'p',
          'Falsifying chain: ' +
            v.witness_path
              .map(
                (w, i) =>
                  `w${w}` +
                  (i < v.witness_agent_links.length ? ` —${v.witness_agent_links[i]}→ ` : ''),
              )
              .join(''),
        ),
      );
    }
    const table = el('table');
    const h = el('tr');
    for (const col of [
      'Class',
      ...v.group.map((a) => a + ' local state'),
      v.root_proposition + ' (root)',
      v.proposition + ' (target)',
      'Operator truth',
      'Depths',
    ])
      h.append(el('th', col));
    table.append(h);
    const path = new Set(v.witness_path);
    for (const w of v.quotient_worlds) {
      const tr = el('tr');
      const label =
        'w' +
        w.id +
        (w.id === v.root_index ? ' · root' : '') +
        (w.id === v.falsifying_world_index ? ' · falsifies' : '') +
        (path.has(w.id) && w.id !== v.root_index && w.id !== v.falsifying_world_index
          ? ' · chain'
          : '');
      for (const x of [
        label,
        ...v.group.map((a) => w[a]),
        w.q ? 'true' : 'false',
        w.p ? 'true' : 'false',
        v.truth_values[w.id] ? 'true' : 'false',
        w.depths.join(', '),
      ])
        tr.append(el('td', x));
      table.append(tr);
    }
    const det = el('details');
    det.open = v.quotient_worlds.length <= 12;
    det.append(el('summary', 'Reachable observation classes (not concrete timed traces)'));
    const wrap = el('div', undefined, 'table-scroll');
    wrap.append(table);
    det.append(wrap);
    box.append(det);
  }
  function renderWitness(row) {
    const r = row.result;
    const box = $('witnessTable');
    box.replaceChildren();
    renderFiniteRelation(box, r);
    const timedDecisions = (r.witness_audit?.events || []).filter(
      (e) => e.response_age !== undefined,
    );
    if (timedDecisions.length) {
      box.append(
        el('h3', 'Exact-rational receiver deadline audit'),
        el(
          'p',
          'Elapsed time since the receiver sent its own challenge; not the age of an injected ciphertext. Values reconstructed from the native root witness.',
          'muted',
        ),
      );
      const t = el('table');
      const h = el('tr');
      for (const v of ['Session / step', 'Action', 'Response age', 'Deadline', 'Decision'])
        h.append(el('th', v));
      t.append(h);
      for (const e of timedDecisions) {
        const tr = el('tr');
        for (const v of [
          e.session + ' / ' + e.step,
          'L' + e.label,
          e.response_age,
          e.response_deadline,
          e.timeout_rejection
            ? 'REJECT · late'
            : e.age_rejection
              ? 'REJECT · age'
              : e.phase.toUpperCase(),
        ])
          tr.append(el('td', v));
        t.append(tr);
      }
      box.append(t);
    }
    const payloadAges = (r.witness_audit?.events || []).filter(
      (e) => e.received_term_age !== undefined,
    );
    if (payloadAges.length) {
      box.append(
        el('h3', 'Exact-rational actual-payload age audit'),
        el(
          'p',
          'Age equals decision time minus original generation time, not the age since injection. The guard is idealised; this is not an implemented timestamp check.',
          'muted',
        ),
      );
      const t = el('table');
      const h = el('tr');
      for (const v of ['Session / step', 'Actual payload', 'Generation', 'Age / limit', 'Decision'])
        h.append(el('th', v));
      t.append(h);
      for (const e of payloadAges) {
        const tr = el('tr');
        for (const v of [
          e.session + ' / ' + e.step,
          e.received_term,
          'S' +
            e.generation_session +
            ' · L' +
            e.generation_label +
            ' at t=' +
            e.generation_elapsed,
          e.received_term_age + ' / ' + e.received_term_max_age,
          e.age_rejection
            ? 'REJECT · age'
            : e.timeout_rejection
              ? 'REJECT · deadline'
              : e.phase.toUpperCase(),
        ])
          tr.append(el('td', v));
        t.append(tr);
      }
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(t);
      box.append(wrap);
    }
    if (r.witness_audit?.term_knowledge_audit?.status === 'validated') {
      const a = r.witness_audit.term_knowledge_audit;
      box.append(el('h3', 'Symbolic term derivation replay'), el('p', a.scope, 'muted'));
      const t = el('table');
      const h = el('tr');
      for (const v of ['Depth / action', 'Agent', 'New derivable terms']) h.append(el('th', v));
      t.append(h);
      for (const x of a.knowledge_changes) {
        const tr = el('tr');
        [x.depth + ' / L' + x.label, x.agent, x.new_terms.join(', ')].forEach((v) =>
          tr.append(el('td', v)),
        );
        t.append(tr);
      }
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(t);
      box.append(wrap);
      const det = el('details');
      det.append(
        el('summary', 'Final term knowledge by agent'),
        el(
          'pre',
          Object.entries(a.final_knowledge)
            .map(([a, ks]) => a + ': ' + ks.join(', '))
            .join('\n'),
        ),
      );
      box.append(det);
      if (a.timing_report_audit) {
        const q = a.timing_report_audit;
        box.append(el('h3', 'Local timing reports at witness endpoint'), el('p', q.scope, 'muted'));
        const tt = el('table'),
          hh = el('tr');
        hh.append(el('th', 'Agent'), el('th', 'Sampled threshold reports'));
        tt.append(hh);
        for (const [agent, mem] of Object.entries(q.final_reports)) {
          const tr = el('tr');
          tr.append(
            el('td', agent),
            el(
              'td',
              Object.entries(mem)
                .map(
                  ([slot, report]) =>
                    slot
                      .replace(':deadline', ' · deadline')
                      .replace(':received_age', ' · received age') +
                    ' · ' +
                    report,
                )
                .join('; ') || 'None recorded',
            ),
          );
          tt.append(tr);
        }
        box.append(tt);
      }
      if (a.binding_sends) {
        box.append(el('h3', 'Accepted bindings and substituted SEND audit'));
        const t = el('table'),
          h = el('tr');
        for (const v of ['Agent', 'Binding', 'Successor message', 'Depth / label'])
          h.append(el('th', v));
        t.append(h);
        for (const r of a.binding_sends) {
          const tr = el('tr');
          for (const v of [
            r.owner,
            r.binding + ' = ' + r.value,
            r.message,
            r.depth + ' / L' + r.label,
          ])
            tr.append(el('td', v));
          t.append(tr);
        }
        box.append(
          t,
          el(
            'p',
            Object.entries(a.final_decision_memory || {})
              .flatMap(([owner, mem]) =>
                Object.entries(mem)
                  .filter(([k]) => k.endsWith(':binding'))
                  .map(([slot, value]) => owner + ' · ' + slot + ' = ' + value),
              )
              .join('; ') || 'No binding recorded.',
            'muted',
          ),
        );
      }
      if (a.final_decision_memory) {
        const t = el('table');
        const head = el('tr');
        head.append(el('th', 'Agent'), el('th', 'Own recorded decisions'));
        t.append(head);
        for (const [agent, mem] of Object.entries(a.final_decision_memory)) {
          const tr = el('tr');
          tr.append(
            el('td', agent),
            el(
              'td',
              Object.entries(mem)
                .filter(([slot]) => slot.split(':').length === 2)
                .map(([slot, verdict]) => slot + ' · ' + verdict)
                .join('; ') || 'None recorded',
            ),
          );
          t.append(tr);
        }
        box.append(el('h3', 'Local decision memory at witness endpoint'), t);
      }
    }
    if (r.authentication) {
      const a = r.authentication;
      box.append(el('h3', 'Running / Commit correspondence'), el('p', a.property.english, 'muted'));
      if (a.history) {
        const h = a.history;
        const t = el('table');
        const tr = el('tr');
        for (const v of [
          'Event',
          'Depth',
          'Session',
          'Nonce pair',
          'Eligible prior Running events',
        ])
          tr.append(el('th', v));
        t.append(tr);
        for (const [i, e] of h.running.entries()) {
          const r = el('tr');
          for (const v of ['Running #' + (i + 1), e.depth, e.session, noncePair(e.tuple), '—'])
            r.append(el('td', v));
          t.append(r);
        }
        for (const [i, e] of h.commits.entries()) {
          const r = el('tr');
          for (const v of [
            'Commit #' + (i + 1),
            e.depth,
            e.session,
            noncePair(e.tuple),
            h.eligible_running_indices[i].map((j) => j + 1).join(', ') || 'None',
          ])
            r.append(el('td', v));
          t.append(r);
        }
        const wrap = el('div', undefined, 'table-scroll');
        wrap.append(t);
        box.append(
          wrap,
          el(
            'p',
            h.injective_matching === null
              ? 'No one-to-one strict-earlier matching exists.'
              : 'One-to-one matching: ' +
                  h.injective_matching.map((j) => 'Running #' + (j + 1)).join(', '),
            'muted',
          ),
        );
      }
    }
    if (r.depth_results) {
      box.append(
        el('h3', 'Bounded reachability across depths'),
        el(
          'p',
          r.checked_depth != null
            ? 'Witness at native depth ' + r.checked_depth + ' (maximum ' + r.bound + ')'
            : 'No witness returned; inspect all checked depths.',
          'muted',
        ),
      );
      const t = el('table');
      const h = el('tr');
      h.append(el('th', 'Native depth'), el('th', 'Status'));
      t.append(h);
      for (const d of r.depth_results) {
        const tr = el('tr');
        tr.append(el('td', d.depth), el('td', d.status.toUpperCase()));
        t.append(tr);
      }
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(t);
      box.append(wrap);
    }
    if (r.discrete_overapproximation) {
      const d = r.discrete_overapproximation;
      box.append(
        el('h3', 'Independent discrete overapproximation'),
        el(
          'p',
          d.status === 'no_counterpair'
            ? 'No abstract counterpair: absence is certified for this declared model.'
            : d.status === 'inconclusive'
              ? 'Abstract overlap found; no timed verdict follows.'
              : 'Check incomplete; no verdict.',
        ),
        el(
          'p',
          `${d.states} location vectors; ${d.overlap_count ?? '—'} overlapping observation projections. ${d.scope}`,
          'muted',
        ),
      );
    }
    if (r.finite_crosscheck) {
      const x = r.finite_crosscheck;
      box.append(
        el('h3', 'Independent complete finite-quotient check'),
        el(
          'p',
          String(x.status).toUpperCase() +
            ' · ' +
            (x.world_count ?? '—') +
            ' observation classes. ' +
            x.scope,
          'muted',
        ),
      );
      if (x.agrees === false)
        box.append(el('p', 'WARNING: native and finite checks disagree.', 'error-text'));
      if (x.artifact) {
        const a = el('a', 'Inspect finite quotient and relation report');
        a.href = '/api/artifact/solver/' + x.artifact;
        a.target = '_blank';
        a.rel = 'noopener';
        box.append(a);
      }
    }
    if (r.paired_witness) {
      const p = r.paired_witness;
      box.append(
        el('h3', 'Independent fixed-cut honest / replay counterpair'),
        el('p', String(p.status).toUpperCase() + ' · ' + p.scope, 'muted'),
      );
      if (p.witness_status === 'validated') {
        box.append(
          el(
            'p',
            `A's equal endpoint projection (components ${p.observer_components.join(', ')}): [${p.projection.join(', ')}]`,
          ),
        );
        const t = el('table');
        const hr = el('tr');
        for (const a of ['Alternative', 'Local decision', 'Received challenge', 'Elapsed time'])
          hr.append(el('th', a));
        const head = el('thead');
        head.append(hr);
        t.append(head);
        const body = el('tbody');
        for (const [label, a] of [
          ['Honest', p.honest],
          ['Replay', p.replay],
        ]) {
          const tr = el('tr');
          for (const v of [
            label,
            a.replay_provenance.decision,
            a.replay_provenance.actual_challenge,
            a.total_elapsed,
          ])
            tr.append(el('td', v));
          body.append(tr);
        }
        t.append(body);
        const wrap = el('div', undefined, 'table-scroll');
        wrap.append(t);
        box.append(wrap);
        for (const [label, a] of [
          ['Honest path', p.honest],
          ['Replay path', p.replay],
        ]) {
          const det = el('details');
          det.append(
            el('summary', label),
            el(
              'pre',
              a.events
                .map(
                  (e) =>
                    `${e.depth}  t=${e.elapsed}  ${e.session}/${e.step} ${e.sender}->${e.receiver} ${e.phase} L${e.label}${e.response_decision ? ' · ' + e.response_decision : ''}`,
                )
                .join('\n'),
            ),
          );
          box.append(det);
        }
      }
      if (p.artifact) {
        const a = el('a', 'Download pair SMT-LIB');
        a.href = '/api/artifact/smt/' + p.artifact;
        a.target = '_blank';
        a.rel = 'noopener';
        box.append(a);
      }
    }
    text(
      'witnessNote',
      r.witness_note ||
        (r.exact_finite_modal || r.exact_bounded_common
          ? 'Complete finite quotient + native relation evaluation. This is observation-class evidence, not an ordinary timed execution trace.'
          : 'No concrete root valuation requested or available. A SAT result alone is not a trace.'),
    );
    if (r.witness_audit?.status === 'validated') {
      const a = r.witness_audit;
      box.append(
        el('h3', 'Validated protocol events'),
        el(
          'p',
          `Exact elapsed time: ${a.total_elapsed}. Source replay checked ${a.steps} steps.`,
          'muted',
        ),
      );
      if (a.replay_provenance) {
        const p = a.replay_provenance;
        box.append(
          el('h3', 'Validated replay provenance'),
          el('p', p.decision || 'No response decision yet.'),
          el(
            'p',
            `Actual challenge: ${p.actual_challenge}; expected: ${p.expected_challenge}. ${p.capture && p.injection ? `Captured at depth ${p.capture.depth}, replayed at depth ${p.injection.depth}.` : ''}`,
            'muted',
          ),
        );
      }
      const table = el('table');
      const h = el('thead'),
        hr = el('tr');
      for (const v of ['Depth', 'Time', 'Session / step', 'Event', 'Decision / age'])
        hr.append(el('th', v));
      h.append(hr);
      table.append(h);
      const b = el('tbody');
      for (const e of a.events || []) {
        const rr = el('tr');
        [
          e.depth,
          e.elapsed,
          `${e.session} / ${e.step}`,
          `${e.sender} → ${e.receiver} · ${e.phase.toUpperCase()} (L${e.label})${e.joint_size > 1 ? ' · joint L' + e.encoded_label : ''}`,
          [
            e.outcome
              ? e.outcome +
                (e.age !== undefined
                  ? ` · ${e.term} age ${e.age}, LF ${e.lifetime}`
                  : e.response_age !== undefined
                    ? ` · ${e.deadline_clock}: ${e.response_age} / deadline ${e.response_deadline}`
                    : '')
              : '',
            e.provenance || '',
            e.response_decision || '',
          ]
            .filter(Boolean)
            .join(' · ') || '—',
        ].forEach((v) => rr.append(el('td', v)));
        b.append(rr);
      }
      table.append(b);
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(table);
      box.append(wrap);
    }
    if (r.root_witness) {
      const table = el('table');
      const thead = el('thead'),
        tr = el('tr');
      for (const t of [
        'Depth',
        'Delay (native value)',
        'Changed locations',
        'Nonzero native action values',
      ])
        tr.append(el('th', t));
      thead.append(tr);
      table.append(thead);
      const tbody = el('tbody');
      let prev = {};
      for (const s of r.root_witness) {
        const rr = el('tr');
        const changes = Object.entries(s.locations)
          .filter(([k, v]) => prev[k] !== v)
          .map(([k, v]) => `#${k}: ${prev[k] === undefined ? '' : `s${prev[k]} → `}s${v}`);
        const acts = Object.entries(s.actions)
          .filter(([_, v]) => v !== 0)
          .map(([k, v]) => `#${k}: ${v}`);
        [s.depth, s.time_value || '—', changes.join(', ') || '—', acts.join(', ') || '—'].forEach(
          (v) => rr.append(el('td', v)),
        );
        tbody.append(rr);
        prev = s.locations;
      }
      table.append(tbody);
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(table);
      const raw = el('details');
      raw.append(el('summary', 'Raw native component valuations'), wrap);
      box.append(raw);
    } else if (r.exact_bounded_common && r.artifact && !r.finite_relation) {
      const token = r.artifact;
      fetch('/api/artifact/solver/' + token)
        .then((x) => (x.ok ? x.json() : null))
        .then((e) => {
          if (!e || state.history[state.selectedRun]?.result.artifact !== token) return;
          box.append(
            el(
              'p',
              `${r.finite_world_classes ?? '—'} reachable observation classes · ${r.finite_components ?? '—'} connected components.`,
              'muted',
            ),
          );
          if (e.witness_path?.length)
            box.append(
              el(
                'pre',
                `Falsifying class path: ${e.witness_path.join(' → ')}\nAgent links: ${(e.witness_agent_links || []).join(', ')}`,
              ),
            );
        })
        .catch(() => {});
    }
  }
  function download(name, data, type = 'application/json') {
    const url = URL.createObjectURL(new Blob([data], { type }));
    const a = el('a');
    a.href = url;
    a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  async function exportExperiment() {
    const row = state.history[state.selectedRun];
    const data = {
      format: 'TimeSec-K experiment v1',
      tool_version: document.querySelector('meta[name="timesec-version"]')?.content || null,
      exported_at: new Date().toISOString(),
      configuration: row?.configuration || options(),
      model_sha256: row?.model_sha256 || state.data?.model_sha256,
      source_files: row?.source_files || state.data?.source_files || {},
      import_settings:
        row?.import_settings || state.projectMeta[current()]?.import_settings || null,
      result: row?.result || null,
      artifacts: {},
    };
    if (row?.result.finite_crosscheck?.artifact) {
      try {
        const p = await fetch('/api/artifact/solver/' + row.result.finite_crosscheck.artifact);
        data.artifacts.finite_quotient = p.ok ? await p.text() : null;
      } catch {
        data.artifacts.finite_quotient = null;
      }
    }
    if (row?.result.paired_witness?.artifact) {
      try {
        const p = await fetch('/api/artifact/smt/' + row.result.paired_witness.artifact);
        data.artifacts.pair_smt = p.ok ? await p.text() : null;
      } catch {
        data.artifacts.pair_smt = null;
      }
    }
    if (row?.result.artifact) {
      for (const k of ['smt', 'solver', 'generator', 'observers', 'formula']) {
        try {
          const r = await fetch(`/api/artifact/${k}/${row.result.artifact}`);
          data.artifacts[k] = r.ok ? await r.text() : null;
        } catch {
          data.artifacts[k] = null;
        }
      }
    }
    try {
      const cfg = data.configuration;
      const f = await request(
        '/api/model-files?model=' +
          encodeURIComponent(cfg.model) +
          '&engine=' +
          encodeURIComponent(cfg.engine),
      );
      if (f.model_sha256 === data.model_sha256) {
        data.generated_model_files = f.files;
      } else {
        data.generated_model_files = null;
        data.model_export_warning =
          'Model hash differs from the recorded run; generated files omitted.';
      }
    } catch (e) {
      data.generated_model_files = null;
      data.model_export_warning = e.message;
    }
    download('timesec-k-experiment.json', JSON.stringify(data, null, 2));
  }
  function fillImportScenarios(raw, chosen) {
    state.jsonText = raw || '';
    if (!raw) {
      resetSelect($('importScenario'), [['honest', 'honest (reference)']], 'honest');
      text('jsonFileNote', 'No JSON: one reference run will be generated.');
      return;
    }
    const obj = JSON.parse(raw);
    if (
      !Array.isArray(obj.runs) ||
      !obj.runs.length ||
      obj.runs.some((x) => typeof x.name !== 'string')
    )
      throw Error('Interpretations JSON requires a nonempty runs array with names.');
    const rows = obj.runs.map((r) => [
      r.name,
      r.name + (r.overrides?.length ? ' · source override' : ' · reference'),
    ]);
    resetSelect(
      $('importScenario'),
      rows,
      chosen || rows.find((_, i) => !obj.runs[i].overrides?.length)?.[0] || rows[0][0],
    );
    text(
      'jsonFileNote',
      `${rows.length} scenarios loaded. Pure same-session stale scenarios can be compiled with explicit lifetimes and the option below; active scenarios remain source-only.`,
    );
  }
  function syncKnowledgeMode() {
    const active = $('knowledgeMode').value === 'active';
    const finite = $('knowledgeMode').value !== 'legacy';
    $('activePolicyHelp').hidden = !active;
    $('receiverExamples').hidden = !active;
    text('policyExample', active ? 'Load active delivery example' : 'Load complete WMF example');
    $('sessionsInput').max = 3;
    $('lifeInput').disabled = active;
    $('delayInput').disabled = active;
    $('policyFields').hidden = !finite;
    $('policyText').required = finite;
    $('boundInput').max = finite ? 24 : 12;
    if (Number($('boundInput').value) > Number($('boundInput').max))
      $('boundInput').value = $('boundInput').max;
    $('outcomeInput').disabled = finite;
    $('staleInput').disabled = finite;
    if (finite) {
      $('outcomeInput').checked = false;
      $('staleInput').checked = false;
    }
  }
  $('knowledgeMode').addEventListener('change', syncKnowledgeMode);
  $('policyFile').addEventListener('change', async () => {
    const f = $('policyFile').files[0];
    if (!f) return;
    try {
      if (f.size > 65536) throw Error('Policy exceeds 64 KiB.');
      const raw = await f.text();
      JSON.parse(raw);
      $('policyText').value = raw;
      text('importFeedback', '');
    } catch (e) {
      $('policyText').value = '';
      text('importFeedback', e.message);
      $('importFeedback').classList.add('error-text');
    }
  });
  $('policyExample').addEventListener('click', () => {
    if ($('knowledgeMode').value === 'active') {
      $('projectNameInput').value = 'Active delivery · protected nonce';
      $('abText').value = '1. A -> B : {Nonce}KB\n2. B -> A : {Nonce}KA';
      $('sessionsInput').value = 1;
      $('boundInput').value = 10;
      $('lifeInput').value = '';
      $('delayInput').value = '';
      $('varsInput').value = 'Nonce';
      $('abFile').value = '';
      $('jsonFile').value = '';
      $('policyFile').value = '';
      fillImportScenarios('');
      $('policyText').value = JSON.stringify(
        {
          agents: ['A', 'B', 'I'],
          public: ['A', 'B', 'I', 'KA', 'KB', 'KI'],
          inverses: { KA: 'KA-', 'KA-': 'KA', KB: 'KB-', 'KB-': 'KB', KI: 'KI-', 'KI-': 'KI' },
          initial: { A: ['KA-'], B: ['KB-'], I: ['KI-'] },
          extra_generation: { '1:1': ['Nonce#1'] },
          timed_generation: {},
          target_term: 'Nonce#1',
          delivery_choices: {
            '1:1': { drop: true, inject: ['<KB,Nonce#1>', '<KI,Nonce#1>', 'A'] },
          },
          description:
            'Intruder may relay opaque ciphertext, suppress delivery or try explicitly listed terms. KB- is protected.',
        },
        null,
        2,
      );
      syncKnowledgeMode();
      text(
        'importFeedback',
        'Active example loaded. Matching relay, suppression, public-term injection and re-encryption are distinct checks.',
      );
      $('importFeedback').classList.remove('error-text');
      return;
    }
    const mode = $('knowledgeMode').value === 'joint' ? 'joint' : 'singleton';
    $('projectNameInput').value = 'WMF explicit-key example';
    $('abText').value = '1. A -> S: A, {Ta, B, KAB}KAS\n2. S -> B: {Ts, A, KAB}KBS';
    $('sessionsInput').value = 1;
    $('boundInput').value = 4;
    $('lifeInput').value = 'Ta:9;Ts:9';
    $('delayInput').value = '';
    $('varsInput').value = 'KAB';
    $('abFile').value = '';
    $('jsonFile').value = '';
    $('policyFile').value = '';
    fillImportScenarios('');
    $('policyText').value = JSON.stringify(
      {
        agents: ['A', 'B', 'I', 'S'],
        public: ['A', 'B', 'I', 'S'],
        inverses: { KAS: 'KAS', KBS: 'KBS' },
        initial: { A: ['KAS'], B: ['KBS'], I: [], S: ['KAS', 'KBS'] },
        extra_generation: { '1:1': ['KAB#1'] },
        timed_generation: { '1:1': ['Ta#1'], '1:2': ['Ts#1'] },
        target_term: 'KAB#1',
        description: 'Shared long-term keys are protected; KAB is freshly generated by A.',
      },
      null,
      2,
    );
    $('knowledgeMode').value = mode;
    syncKnowledgeMode();
    text('importFeedback', 'Example loaded. Review the assumptions before building.');
    $('importFeedback').classList.remove('error-text');
  });
  function loadReceiverExample(rule) {
    $('policyExample').click();
    $('sessionsInput').value = 2;
    $('boundInput').value = 18;
    const p = JSON.parse($('policyText').value);
    p.extra_generation['2:1'] = ['Nonce#2'];
    p.delivery_choices = { '2:2': { drop: true, inject: ['<KA,Nonce#1>', '<KA,Nonce#2>', 'A'] } };
    p.receiver_checks = { '2:2': rule };
    p.description =
      'Two ground sessions with protected private keys. Receiver A applies ' +
      rule +
      ' to the response in session 2.';
    $('projectNameInput').value =
      rule === 'session_nonce' ? 'Receiver check · nonce bound' : 'Receiver check · shape only';
    $('policyText').value = JSON.stringify(p, null, 2);
    text(
      'importFeedback',
      'Two-session example loaded. A expects its own Nonce#2; I may relay the captured response from session 1.',
    );
    $('importFeedback').classList.remove('error-text');
  }
  $('shapeExample').addEventListener('click', () => loadReceiverExample('ciphertext_shape'));
  $('nonceExample').addEventListener('click', () => loadReceiverExample('session_nonce'));
  function loadDecisionKnowledgeExample(observe, replay = false) {
    loadReceiverExample(replay ? 'ciphertext_shape' : 'session_nonce');
    const p = JSON.parse($('policyText').value);
    p.observe_receiver_decisions = observe;
    if (!replay) {
      $('sessionsInput').value = 1;
      $('boundInput').value = 10;
      delete p.extra_generation['2:1'];
      p.delivery_choices = { '1:2': { drop: true, inject: ['<KA,Nonce#1>', 'A'] } };
      p.receiver_checks = { '1:2': 'session_nonce' };
    }
    p.description = replay
      ? 'A remembers its own acceptance, without the global match flag.'
      : 'Same execution and receiver rule; ' +
        (observe ? 'A observes terms and its own decisions.' : 'A observes terms only.');
    $('projectNameInput').value = replay
      ? 'Knowledge · replay ambiguity'
      : observe
        ? 'Knowledge · own decisions'
        : 'Knowledge · terms only';
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
    $('importFeedback').classList.remove('error-text');
  }
  $('termsOnlyExample').addEventListener('click', () => loadDecisionKnowledgeExample(false));
  $('decisionMemoryExample').addEventListener('click', () => loadDecisionKnowledgeExample(true));
  $('decisionReplayExample').addEventListener('click', () =>
    loadDecisionKnowledgeExample(true, true),
  );
  function loadDeadlineExample(kind) {
    const two = kind !== 'single';
    loadDecisionKnowledgeExample(true, two);
    const p = JSON.parse($('policyText').value),
      slot = two ? '2:2' : '1:2';
    p.receiver_checks[slot] = kind === 'shape' ? 'ciphertext_shape' : 'session_nonce';
    p.receiver_deadlines = { [slot]: 5 };
    p.description =
      'Response deadline 5 from own challenge SEND to decision; ' +
      p.receiver_checks[slot] +
      '; own verdict observed, clocks hidden.';
    $('projectNameInput').value = two
      ? kind === 'shape'
        ? 'Timed · shape + deadline'
        : 'Timed · nonce + deadline'
      : 'Timed · own response deadline';
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
    $('importFeedback').classList.remove('error-text');
  }
  $('deadlineExample').addEventListener('click', () => loadDeadlineExample('single'));
  $('replayDeadlineExample').addEventListener('click', () => loadDeadlineExample('shape'));
  $('replayNonceDeadlineExample').addEventListener('click', () => loadDeadlineExample('nonce'));
  function loadReceivedAgeExample(kind) {
    const one = kind === 'age_only';
    loadDeadlineExample(one ? 'single' : kind === 'shape_both' ? 'shape' : 'nonce');
    const p = JSON.parse($('policyText').value);
    p.received_term_max_age = { [one ? '1:2' : '2:2']: one ? 3 : 5 };
    if (one) delete p.receiver_deadlines;
    p.description =
      'Idealised age from actual payload generation; ' +
      (one ? 'age only' : 'response deadline also checked') +
      '; clocks hidden, own verdict observed.';
    $('projectNameInput').value = one
      ? 'Age · single session'
      : kind === 'shape_both'
        ? 'Age · shape + deadline'
        : 'Age · nonce + deadline';
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
    $('importFeedback').classList.remove('error-text');
  }
  $('ageOnlyExample').addEventListener('click', () => loadReceivedAgeExample('age_only'));
  $('shapeAgeExample').addEventListener('click', () => loadReceivedAgeExample('shape_both'));
  $('nonceAgeExample').addEventListener('click', () => loadReceivedAgeExample('nonce_both'));
  function loadTimingKnowledgeExample(kind) {
    loadReceivedAgeExample('shape_both');
    const p = JSON.parse($('policyText').value);
    if (kind !== 'verdict_only')
      p.receiver_timing_observations = {
        '2:2': kind === 'deadline_only' ? ['deadline'] : ['deadline', 'received_age'],
      };
    if (kind === 'ambiguous_origin') p.received_term_max_age['2:2'] = 3;
    const labels = {
      verdict_only: 'verdict only',
      deadline_only: 'deadline report',
      both_reports: 'both reports',
      ambiguous_origin: 'origin ambiguity',
    };
    p.description =
      'Threshold reports: ' +
      labels[kind] +
      '; exact clocks hidden. Actual-age reports assume an idealised trusted sensor.';
    $('projectNameInput').value = 'Timing knowledge · ' + labels[kind];
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
    $('importFeedback').classList.remove('error-text');
  }
  for (const [id, kind] of [
    ['timingVerdictExample', 'verdict_only'],
    ['timingDeadlineExample', 'deadline_only'],
    ['timingBothExample', 'both_reports'],
    ['timingAmbiguityExample', 'ambiguous_origin'],
  ])
    $(id).addEventListener('click', () => loadTimingKnowledgeExample(kind));
  $('affineCrossExample').addEventListener('click', () => {
    loadTimingKnowledgeExample('both_reports');
    const p = JSON.parse($('policyText').value);
    p.delivery_choices['1:2'] = { drop: true, inject: ['<KA,Nonce#2>'] };
    p.receiver_checks['1:2'] = 'ciphertext_shape';
    p.receiver_deadlines['1:2'] = 2;
    p.received_term_max_age['1:2'] = 1;
    p.receiver_timing_observations['1:2'] = ['deadline', 'received_age'];
    p.description =
      'Two controlled responses and reciprocal replay; session 1 baseline deadline 2, actual-age limit 1; both local reports.';
    $('boundInput').value = 24;
    $('projectNameInput').value = 'Cross-session replay: two timed receiver checks';
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
  });
  function loadBindingExample(kind) {
    loadTimingKnowledgeExample('both_reports');
    const p = JSON.parse($('policyText').value);
    $('abText').value += '\n3. A -> B : {Nonce, A}KB';
    $('boundInput').value = 24;
    p.receiver_bindings = { '2:2': 'Nonce#2' };
    p.receiver_checks['2:2'] = kind.endsWith('nonce') ? 'session_nonce' : 'ciphertext_shape';
    if (!kind.startsWith('timed'))
      for (const k of [
        'receiver_deadlines',
        'received_term_max_age',
        'receiver_timing_observations',
      ])
        delete p[k];
    p.description =
      'Bind actual accepted atomic payload and use it in the final outgoing message. ' + kind;
    $('projectNameInput').value = 'Binding · ' + kind.replace('_', ' ');
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
    $('importFeedback').classList.remove('error-text');
  }
  for (const [id, kind] of [
    ['bindingShapeExample', 'shape'],
    ['bindingNonceExample', 'nonce'],
    ['bindingTimedShapeExample', 'timed_shape'],
    ['bindingTimedNonceExample', 'timed_nonce'],
  ])
    $(id).addEventListener('click', () => loadBindingExample(kind));

  function loadMultiBindingExample(kind) {
    loadBindingExample(kind);
    const p = JSON.parse($('policyText').value);
    $('abText').value =
      $('abText').value.replace('{Nonce, A}KB', '{Nonce}KB') + '\n4. B -> A : {Nonce}KA';
    p.binding_relays = ['2:3'];
    p.description =
      'Explicit atomic relay chain; intermediate receiver binds at decryptable delivery.';
    $('projectNameInput').value = 'Multi-binding · ' + kind.replace('_', ' ');
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
  }
  for (const [id, kind] of [
    ['multiShapeExample', 'shape'],
    ['multiNonceExample', 'nonce'],
    ['multiTimedShapeExample', 'timed_shape'],
    ['multiTimedNonceExample', 'timed_nonce'],
  ])
    $(id).addEventListener('click', () => loadMultiBindingExample(kind));

  function loadThreeSessionExample(kind) {
    loadMultiBindingExample(kind);
    const p = JSON.parse($('policyText').value);
    $('sessionsInput').value = 3;
    p.extra_generation['3:1'] = ['Nonce#3'];
    for (const f of [
      'delivery_choices',
      'receiver_checks',
      'receiver_deadlines',
      'received_term_max_age',
      'receiver_timing_observations',
      'receiver_bindings',
    ]) {
      p[f]['3:2'] = p[f]['2:2'];
      delete p[f]['2:2'];
    }
    p.delivery_choices['3:2'].inject = ['<KA,Nonce#1>', '<KA,Nonce#2>', '<KA,Nonce#3>', 'A'];
    p.receiver_bindings['3:2'] = 'Nonce#3';
    p.binding_relays = ['3:3'];
    p.description =
      'Three independent interleavable sessions; two other-session response candidates, checked slot 3:2. No chronological order inferred from session indices.';
    $('projectNameInput').value = 'Three sessions · ' + kind.replace('_', ' ');
    $('policyText').value = JSON.stringify(p, null, 2);
    text('importFeedback', p.description);
  }
  $('threeTimedShapeExample').addEventListener('click', () =>
    loadThreeSessionExample('timed_shape'),
  );
  $('threeTimedNonceExample').addEventListener('click', () =>
    loadThreeSessionExample('timed_nonce'),
  );

  function openImport(clone = false) {
    $('importForm').reset();
    state.jsonText = '';
    fillImportScenarios('');
    text('importFeedback', '');
    $('importFeedback').classList.remove('error-text');
    if (clone && state.data?.source_files?.ab) {
      $('projectNameInput').value =
        (state.projectMeta[current()]?.source || state.data.label) + ' copy';
      $('abText').value = state.data.source_files.ab;
      const meta = state.projectMeta[current()];
      $('sessionsInput').value = meta?.sessions || 1;
      $('boundInput').value = $('bound').value || 2;
      fillImportScenarios(
        state.data.source_files.interpretations || '',
        $('scenarioSelect').value || state.scenarios?.selected,
      );
      const settings = meta?.import_settings;
      if (settings) {
        $('lifeInput').value = Object.entries(settings.lifetimes || {})
          .map((x) => x.join(':'))
          .join(';');
        $('delayInput').value = Object.entries(settings.delays || {})
          .map((x) => x.join(':'))
          .join(';');
        $('varsInput').value = settings.session_vars || '';
        $('outcomeInput').checked = !!settings.outcome_observers;
        $('staleInput').checked = !!settings.compile_stale;
        $('knowledgeMode').value = settings.knowledge_mode || 'legacy';
        if (settings.key_policy)
          $('policyText').value =
            state.data.source_files.key_policy || JSON.stringify(settings.key_policy, null, 2);
      }
    }
    syncKnowledgeMode();
    $('importDialog').showModal();
  }
  $('importBtn').addEventListener('click', () => openImport(false));
  $('cloneProject').addEventListener('click', () => openImport(true));
  document.querySelectorAll('[data-close]').forEach((b) =>
    b.addEventListener('click', () => {
      if (!state.importBusy) $(b.dataset.close).close();
    }),
  );
  $('importDialog').addEventListener('cancel', (e) => {
    if (state.importBusy) e.preventDefault();
  });
  $('abFile').addEventListener('change', async () => {
    const f = $('abFile').files[0];
    if (!f) return;
    if (f.size > 65536) {
      text('importFeedback', 'Alice–Bob file exceeds 64 KiB.');
      return;
    }
    $('abText').value = await f.text();
    if (!$('projectNameInput').value) $('projectNameInput').value = f.name.replace(/\.[^.]+$/, '');
  });
  $('jsonFile').addEventListener('change', async () => {
    const f = $('jsonFile').files[0];
    try {
      if (!f) return fillImportScenarios('');
      if (f.size > 262144) throw Error('JSON exceeds 256 KiB.');
      fillImportScenarios(await f.text());
      text('importFeedback', '');
    } catch (e) {
      state.jsonText = '';
      $('importScenario').replaceChildren();
      text('importFeedback', e.message);
      $('importFeedback').classList.add('error-text');
    }
  });
  $('importForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (state.importBusy) return;
    state.importBusy = true;
    $('buildBtn').disabled = true;
    text('importFeedback', 'Validating sources, generating automata and observation maps…');
    $('importFeedback').classList.remove('error-text');
    try {
      const body = {
        name: $('projectNameInput').value,
        ab: $('abText').value,
        interpretations: state.jsonText,
        scenario: $('importScenario').value,
        sessions: Number($('sessionsInput').value),
        bound: Number($('boundInput').value),
        lifetimes: $('lifeInput').disabled ? '' : $('lifeInput').value,
        delays: $('delayInput').disabled ? '' : $('delayInput').value,
        session_vars: $('varsInput').value,
        outcome_observers: $('outcomeInput').checked,
        compile_stale: $('staleInput').checked,
        knowledge_mode: $('knowledgeMode').value,
      };
      if (body.knowledge_mode !== 'legacy') body.key_policy = $('policyText').value;
      const r = await request('/api/import', body);
      $('importDialog').close();
      await refreshCatalog(r.model);
      await loadModel();
      tab('model');
      status(r.message + ' Choose a property and run verification.');
    } catch (err) {
      text('importFeedback', err.message);
      $('importFeedback').classList.add('error-text');
    } finally {
      state.importBusy = false;
      $('buildBtn').disabled = false;
    }
  });
  function loadAuthFormula(name, within = true) {
    $('formula').value = 'reach';
    $('typedFormula').value = 'EF(' + name + ')';
    state.typed = true;
    state.lastParsed = null;
    $('withinDepth').checked = within;
    updateControls();
    validateFormula(false);
  }
  function renderAuthentication() {
    const box = $('authProperties');
    box.replaceChildren();
    for (const p of state.data?.authentication_properties || []) {
      const b = el('button', p.title);
      b.title = p.english;
      b.addEventListener('click', () => {
        if (!state.busy && !state.loading) loadAuthFormula(p.id);
      });
      box.append(b);
    }
  }
  for (const [policy, name, title] of [
    ['age', 'bad_agreement_A', 'A: agreement violation (age only)'],
    ['age', 'bad_payload_agreement_A', 'A: received-payload non-injective violation'],
    ['age', 'bad_payload_injective_A', 'A: received-payload injective violation'],
    ['both_binding', 'bad_agreement_A', 'A: agreement with session binding'],
    ['b_binding', 'bad_agreement_B', 'B: agreement with session binding'],
  ]) {
    const b = el('button');
    b.append(
      el('span', title, 'example-name'),
      el('span', 'SSTIIS · exact k=24 · EF(' + name + ')', 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const id = 'sstis_full_core_' + policy;
      if (!state.config?.models?.[id]) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== id || !state.data) return;
      $('bound').value = 24;
      loadAuthFormula(name, false);
      tab('model');
    });
    $('authExampleList').append(b);
  }

  function renderKP() {
    const r = state.data?.kp_experiment;
    $('kpPanel').hidden = !r;
    const detail = $('kpDetails'),
      buttons = $('kpProperties');
    detail.replaceChildren();
    buttons.replaceChildren();
    if (!r) return;
    text('kpScope', r.scope);
    if (r.active_delivery?.decisions?.length) {
      const tr = el('tr');
      tr.append(
        el('th', 'Local observation'),
        el(
          'td',
          r.key_policy?.receiver_bindings
            ? 'Closed term set + own decisions + accepted atomic binding; configured timing reports if enabled. No global provenance.'
            : r.key_policy?.receiver_timing_observations
              ? 'Closed term set + own verdicts + selected threshold reports. Exact clocks and global provenance are hidden.'
              : r.key_policy?.observe_receiver_decisions
                ? 'Closed term set + own accept/reject per checked slot. Global correctness is not observed.'
                : 'Closed term set only. Own accept/reject history is not observed.',
        ),
      );
      detail.append(tr);
    }
    for (const [a, b] of [
      [
        'Key assumption',
        r.key_policy?.description ||
          (r.compromised_KA_private
            ? 'I initially knows KA- (explicit compromise)'
            : 'Only the rightful owner initially knows each private key'),
      ],
      [
        'Agent knowledge states',
        Object.entries(r.component_counts)
          .map(([a, n]) => a + ': ' + n)
          .join(', '),
      ],
      [
        'Source notes',
        r.source_correction || 'Original honest message schedule, explicit lifetime 9',
      ],
    ]) {
      const tr = el('tr');
      tr.append(el('th', a), el('td', b));
      detail.append(tr);
    }
    for (const [a, label] of r.secret
      ? Object.keys(r.component_counts).map((a) => [
          a + ':' + r.secret,
          `Agent ${a} derives ${r.secret}`,
        ])
      : [
          ['I:Ta#1', 'Intruder derives Ta'],
          ['I:Tb#1', 'Intruder derives Tb'],
          ['I:<KA,Ta#1|Tb#1>', 'Intruder derives response ciphertext'],
          ['A:Tb#1', 'A derives Tb'],
          ['B:Ta#1', 'B derives Ta'],
        ]) {
      const atom = r.properties[a];
      if (!atom) continue;
      const b = el('button', label + ' · ' + atom);
      b.addEventListener('click', () => {
        $('formula').value = 'reach';
        $('rootAtom').value = atom;
        $('sameAtom').checked = true;
        $('withinDepth').checked = true;
        applyPreset();
      });
      buttons.append(b);
    }
    if (r.completion_atoms) {
      const tr = el('tr');
      tr.append(
        el('th', 'Non-vacuity control'),
        el(
          'td',
          'Verify normal completion for each session before interpreting an UNSAT secrecy query. Individual session completion is not joint completion.',
        ),
      );
      detail.append(tr);
      for (const [sid, atom] of Object.entries(r.completion_atoms)) {
        const b = el('button', `Session ${sid}: normal completion · ${atom}`);
        b.addEventListener('click', () => {
          $('formula').value = 'reach';
          $('rootAtom').value = atom;
          $('sameAtom').checked = true;
          $('withinDepth').checked = true;
          const m = state.projectMeta[current()];
          $('bound').value = Math.min(
            24,
            Math.max(Number($('bound').value), (r.active_delivery ? 6 : 4) * m.steps * m.sessions),
          );
          applyPreset();
        });
        buttons.append(b);
      }
    }
    if (r.active_delivery) {
      const tr = el('tr');
      tr.append(
        el('th', 'Active delivery choices'),
        el(
          'td',
          r.active_delivery.branches.length +
            ' alternatives. ' +
            (r.active_delivery.decisions?.length
              ? r.active_delivery.binding_paths
                ? 'Checked slots separate raw receipt from decision; explicit bindings permit substituted successor messages.'
                : 'Checked slots separate raw receipt from receiver decision. Only matching terms resume the ground schedule.'
              : 'Direct delivery remains possible; only an exactly matching term resumes the ground schedule.'),
        ),
      );
      detail.append(tr);
      const selectBranch = (label, atom) => {
        const b = el('button', label + ' · ' + atom);
        b.addEventListener('click', () => {
          $('formula').value = 'reach';
          $('rootAtom').value = atom;
          $('sameAtom').checked = true;
          $('withinDepth').checked = true;
          const m = state.projectMeta[current()];
          $('bound').value = Math.min(
            24,
            Math.max(Number($('bound').value), 6 * m.steps * m.sessions),
          );
          applyPreset();
        });
        buttons.append(b);
      };
      for (const branch of r.active_delivery.branches) {
        const prefix = `S${branch.session} / step ${branch.step}: `;
        if (branch.kind === 'drop') selectBranch(prefix + 'suppressed', branch.atom);
        else {
          selectBranch(
            prefix + 'I sends ' + branch.message + (branch.match ? ' (matching relay)' : ''),
            branch.transit_atom,
          );
          if (
            branch.unmatched_atom &&
            !r.active_delivery.decisions?.some((d) => d.delivery_label === branch.deliver_label)
          )
            selectBranch(prefix + 'unmatched receipt ' + branch.message, branch.unmatched_atom);
        }
      }
      if (r.active_delivery.decisions?.length) {
        const tr = el('tr');
        tr.append(
          el('th', 'Receiver policies'),
          el(
            'td',
            Object.entries(r.active_delivery.receiver_checks)
              .map(([slot, rule]) => 'S' + slot.replace(':', ' / step ') + ': ' + rule)
              .join('; '),
          ),
        );
        detail.append(tr);
        if (r.active_delivery.receiver_deadlines) {
          const tr = el('tr');
          tr.append(
            el('th', 'Response deadlines'),
            el(
              'td',
              Object.entries(r.active_delivery.receiver_deadlines)
                .map(
                  ([slot, t]) =>
                    'S' +
                    slot.replace(':', ' / step ') +
                    ': ' +
                    t.clock +
                    ' ≤ ' +
                    t.limit +
                    ' (reset L' +
                    t.generation_label +
                    ')',
                )
                .join('; ') + '. Clock values are not epistemic observations.',
            ),
          );
          detail.append(tr);
        }
        if (r.active_delivery.received_term_timers) {
          const tr = el('tr');
          tr.append(
            el('th', 'Actual-payload age limits'),
            el(
              'td',
              Object.entries(r.active_delivery.received_term_max_age)
                .map(([slot, limit]) => 'S' + slot.replace(':', ' / step ') + ': ' + limit)
                .join('; ') + '. Idealised global age check; no timestamp implementation.',
            ),
          );
          detail.append(tr);
          for (const [term, t] of Object.entries(r.active_delivery.received_term_timers)) {
            const row = el('tr');
            row.append(
              el('th', term + ' · ' + t.clock),
              el(
                'td',
                'Reset at original generation: S' +
                  t.generation_session +
                  ' / step ' +
                  t.generation_step +
                  ' · L' +
                  t.generation_label +
                  ' by ' +
                  t.generator +
                  '. No reset at injection.',
              ),
            );
            detail.append(row);
          }
        }
        for (const d of r.active_delivery.decisions) {
          const prefix = `S${d.session} / step ${d.step}: `;
          selectBranch(
            prefix + 'raw receipt ' + d.message + ' (L' + d.delivery_label + ')',
            d.receipt_atom,
          );
          if (d.accepted_atom)
            selectBranch(prefix + 'wrong acceptance ' + d.message, d.accepted_atom);
          if (d.rejected_atom)
            selectBranch(prefix + 'content rejection ' + d.message, d.rejected_atom);
          if (d.timeout_atom)
            selectBranch(
              prefix + 'late rejection ' + d.message + ' (L' + d.timeout_label + ')',
              d.timeout_atom,
            );
          if (d.age_reject_atom)
            selectBranch(
              prefix + 'payload age rejection ' + d.message + ' (L' + d.age_reject_label + ')',
              d.age_reject_atom,
            );
        }
      }
    }
    if (r.active_delivery?.decisions?.length) {
      const modalButton = (label, root, target, op, depth) => {
        const b = el('button', label);
        b.addEventListener('click', () => {
          if (state.busy || state.loading) return;
          $('typedFormula').value = `EF(${root} & ${op}(${target}))`;
          state.typed = true;
          state.lastParsed = null;
          $('withinDepth').checked = false;
          $('bound').value = depth;
          $('methodSelect').value = 'finite';
          updateControls();
          validateFormula(false);
        });
        buttons.append(b);
      };
      const checkedSlots = Object.keys(r.active_delivery.receiver_checks || {}),
        m = state.projectMeta[current()];
      if (m.sessions === 1 && checkedSlots.includes('1:' + m.steps)) {
        const root = r.completion_atoms['1'],
          owner = r.active_delivery.decisions[0].receiver;
        modalButton(
          'Completion: ' + owner + ' does not know · ' + root,
          root,
          root,
          '~K[' + owner + ']',
          Math.min(24, 4 * m.steps + 2),
        );
      }
      for (const [key, atom] of Object.entries(r.properties)) {
        if (!key.includes(':decision:')) continue;
        const [owner, , sid, step, verdict] = key.split(':');
        const b = el(
          'button',
          owner + ' records ' + verdict + ' · S' + sid + ' / step ' + step + ' · ' + atom,
        );
        b.addEventListener('click', () => {
          $('formula').value = 'reach';
          $('rootAtom').value = atom;
          $('sameAtom').checked = true;
          $('withinDepth').checked = true;
          applyPreset();
        });
        buttons.append(b);
      }
      if (r.key_policy?.receiver_timing_observations) {
        const tr = el('tr');
        tr.append(
          el('th', 'Local timing reports'),
          el(
            'td',
            Object.entries(r.key_policy.receiver_timing_observations)
              .map(([slot, checks]) => slot + ': ' + checks.join(', '))
              .join('; ') + '. Sampled at decision; unperformed checks are absent.',
          ),
        );
        detail.append(tr);
        for (const [key, atom] of Object.entries(r.properties)) {
          if (!key.includes(':timing:')) continue;
          const [owner, , sid, step, check, report] = key.split(':');
          const b = el(
            'button',
            owner +
              ' records ' +
              check.replace('_', ' ') +
              ' ' +
              report +
              ' · S' +
              sid +
              ' / step ' +
              step +
              ' · ' +
              atom,
          );
          b.addEventListener('click', () => {
            $('formula').value = 'reach';
            $('rootAtom').value = atom;
            $('sameAtom').checked = true;
            $('withinDepth').checked = true;
            applyPreset();
          });
          buttons.append(b);
        }
      }
      if (r.active_delivery.binding_paths) {
        const tr = el('tr');
        tr.append(
          el('th', 'Dynamic binding'),
          el(
            'td',
            r.key_policy?.binding_relays
              ? 'Explicit private binding chain. Intermediate delivery requires the inverse key and binds the receiver. Every successor SEND is gated by its local binding.'
              : 'One accepted atomic value; the final SEND is gated by this local binding. Rejections do not bind.',
          ),
        );
        detail.append(tr);
        const seen = new Set();
        for (const path of r.active_delivery.binding_paths) {
          if (seen.has(path.send_label)) continue;
          seen.add(path.send_label);
          const row = el('tr');
          row.append(
            el('th', path.slot + ' · ' + path.bound_value),
            el(
              'td',
              path.message +
                ' · L' +
                path.send_label +
                ' / L' +
                path.deliver_label +
                ' · ' +
                (path.match ? 'reference completion ' : 'substituted completion ') +
                path.completion_atom,
            ),
          );
          detail.append(row);
          const chained = !!r.key_policy?.binding_relays;
          const last = path.next_step === m.steps;
          const button = el(
            'button',
            chained
              ? (path.match ? 'Reference' : 'Wrong-binding') +
                  ' · step ' +
                  path.next_step +
                  (last ? ' completion' : ' delivery') +
                  ' · ' +
                  path.completion_atom
              : (path.match ? 'Reference completion' : 'Wrong-binding completion') +
                  ' · ' +
                  path.completion_atom,
          );
          button.addEventListener('click', () => {
            $('formula').value = 'reach';
            $('rootAtom').value = path.completion_atom;
            $('sameAtom').checked = true;
            $('bound').value = chained
              ? Math.min(40, 4 * path.next_step + (path.match ? 2 : 10))
              : 24;
            $('withinDepth').checked = false;
            $('methodSelect').value = 'auto';
            applyPreset();
          });
          buttons.append(button);
          const flag = r.properties[`${path.receiver}:binding:${path.slot}:${path.bound_value}`];
          if (flag && (!chained || 4 * path.next_step + (path.match ? 2 : 10) <= 24)) {
            modalButton(
              'Delivery: ' + path.receiver + ' does not know own binding · ' + flag,
              path.completion_atom,
              flag,
              '~K[' + path.receiver + ']',
              chained ? 4 * path.next_step + (path.match ? 2 : 10) : 24,
            );
          }
        }
      }
      for (const d of r.active_delivery.decisions.filter((d) => !d.match && d.age_reject_atom)) {
        const root = d.age_reject_atom,
          owner = d.receiver,
          depth = Math.min(24, Math.max(m.bound, 4 * m.steps * m.sessions + 2));
        modalButton(
          'Expired replay: ' + owner + ' does not know this origin · ' + root,
          root,
          root,
          '~K[' + owner + ']',
          depth,
        );
        const flag = r.properties[`${owner}:timing:${d.session}:${d.step}:received_age:fail`];
        if (flag) {
          modalButton(
            'Expired replay: ' + owner + ' does not know own age report · ' + flag,
            root,
            flag,
            '~K[' + owner + ']',
            depth,
          );
          const other = owner === 'A' ? 'B' : 'A';
          modalButton(
            'Expired replay: ' + other + ' does not know age report · ' + flag,
            root,
            flag,
            '~K[' + other + ']',
            depth,
          );
        }
      }
      if (r.key_policy?.observe_receiver_decisions) {
        for (const d of r.active_delivery.decisions.filter(
          (d) => !d.match && d.outcome === 'accept',
        )) {
          const root = d.accepted_atom,
            target = r.properties[`${d.receiver}:decision:${d.session}:${d.step}:accept`];
          if (!target) continue;
          const depth = Math.min(24, Math.max(m.bound, 4 * m.steps * m.sessions + 2));
          modalButton(
            'Wrong acceptance: knows own accept · ' + root,
            root,
            target,
            'K[' + d.receiver + ']',
            depth,
          );
          modalButton(
            'Wrong acceptance: does not know it is wrong · ' + root,
            root,
            root,
            '~K[' + d.receiver + ']',
            depth,
          );
        }
      }
    }
    if (state.data?.joint_experiment) {
      const j = state.data.joint_experiment;
      const tr = el('tr');
      tr.append(
        el('th', 'Joint-event bundles'),
        el(
          'td',
          j.multi_event_bundles +
            ' candidates (guards and pre-state sender checks decide reachability).',
        ),
      );
      detail.append(tr);
      const b = el('button', 'Most recent step is joint · ' + j.scheduler_atom);
      b.addEventListener('click', () => {
        $('formula').value = 'reach';
        $('rootAtom').value = j.scheduler_atom;
        $('sameAtom').checked = true;
        $('withinDepth').checked = false;
        applyPreset();
      });
      buttons.append(b);
      const details = el('details');
      details.append(
        el('summary', 'Encoded joint labels → original events'),
        el(
          'pre',
          Object.entries(j.bundles)
            .filter(([_, ls]) => ls.length > 1)
            .map(([l, ls]) => 'L' + l + ' = ' + ls.map((v) => 'L' + v).join(' + '))
            .join('\n'),
        ),
      );
      buttons.append(details);
    }
    if (r.constructor_send_atom) {
      const b = el('button', 'Intruder sends new ciphertext · ' + r.constructor_send_atom);
      b.addEventListener('click', () => {
        $('formula').value = 'reach';
        $('rootAtom').value = r.constructor_send_atom;
        $('sameAtom').checked = true;
        $('withinDepth').checked = true;
        applyPreset();
      });
      buttons.append(b);
    }
  }
  function renderKPLocal() {
    const host = $('kpLocalStates');
    host.replaceChildren();
    const r = state.data?.kp_knowledge;
    if (!r) return;
    host.append(
      el('h3', 'Environment and finite knowledge states'),
      el(
        'p',
        r.binding_observation
          ? 'Each agent observes its own term set, recorded verdicts, accepted local binding and configured timing reports. Binding records an actual decrypted atom, not global provenance.'
          : r.timing_observation
            ? 'Each agent observes its own term set, recorded verdicts and configured pass/fail reports. Reports are sampled at decisions; missing means not reported. Exact ages, clocks and provenance remain hidden.'
            : r.decision_observation
              ? 'Execution automata and shared clocks are hidden. Each agent observes its own closed term set and recorded accept/reject decisions. Neither candidate provenance nor global correctness is added to decision memory.'
              : 'Execution automata and shared clocks belong to the environment. Agents observe their own closed finite term sets. Neither the global execution nor another agent’s private keys is included automatically.',
        'muted',
      ),
      el(
        'p',
        'Local product enumeration includes states that may be unreachable in the synchronized network. Use verification or the global discrete audit to establish reachability.',
        'muted',
      ),
    );
    for (const [a, x] of Object.entries(r.components)) {
      const d = el('details');
      d.append(
        el('summary', 'Agent ' + a + ' · ' + x.states.length + ' local knowledge states'),
        el('p', 'Initial terms: ' + r.initial[a].join(', '), 'muted'),
      );
      const t = el('table');
      const h = el('tr');
      h.append(el('th', 'Local state'), el('th', 'Derivable terms'));
      if (x.decision_memory) h.append(el('th', 'Own recorded decisions'));
      if (r.timing_observation) h.append(el('th', 'Own timing reports'));
      if (r.binding_observation) h.append(el('th', 'Own accepted binding'));
      t.append(h);
      for (const [i, ks] of x.states.entries()) {
        const tr = el('tr');
        tr.append(el('td', 's' + i), el('td', ks.join(', ')));
        if (x.decision_memory)
          tr.append(
            el(
              'td',
              Object.entries(x.decision_memory[i])
                .filter(([slot]) => slot.split(':').length === 2)
                .map(([slot, verdict]) => slot + ' · ' + verdict)
                .join('; ') || 'None recorded',
            ),
          );
        if (r.timing_observation)
          tr.append(
            el(
              'td',
              Object.entries(x.decision_memory[i] || {})
                .filter(([slot]) => slot.endsWith(':deadline') || slot.endsWith(':received_age'))
                .map(
                  ([slot, report]) =>
                    slot
                      .replace(':deadline', ' · deadline')
                      .replace(':received_age', ' · received age') +
                    ' · ' +
                    report,
                )
                .join('; ') || 'None recorded',
            ),
          );
        if (r.binding_observation)
          tr.append(
            el(
              'td',
              Object.entries(x.decision_memory[i] || {})
                .filter(([slot]) => slot.endsWith(':binding'))
                .map(([slot, value]) => slot.replace(':binding', '') + ' = ' + value)
                .join('; ') || 'None recorded',
            ),
          );
        t.append(tr);
      }
      const wrap = el('div', undefined, 'table-scroll');
      wrap.append(t);
      d.append(wrap);
      host.append(d);
    }
  }

  for (const [mode, label, field, expected] of [
    ['protected', 'Protected keys: intruder derives Ta', 'I:Ta#1', 'UNSAT'],
    ['compromised', 'Compromised A key: intruder derives Ta', 'I:Ta#1', 'SAT'],
    ['relay', 'Opaque relay: intruder captures response', 'I:<KA,Ta#1|Tb#1>', 'SAT'],
    ['relay', 'Opaque relay: intruder derives Ta', 'I:Ta#1', 'UNSAT'],
    ['construction', 'New ciphertext with protected keys', 'constructor', 'UNSAT'],
    ['construction_compromised', 'New ciphertext with compromised A key', 'constructor', 'SAT'],
  ]) {
    const b = el('button');
    b.append(
      el('span', label, 'example-name'),
      el(
        'span',
        'Expected ' +
          expected +
          (['relay', 'compromised', 'construction_compromised'].includes(mode)
            ? ' · exact depth'
            : ' · check all depths'),
        'example-expr',
      ),
    );
    b.addEventListener('click', async () => {
      const id = 'sstis_kp_' + mode,
        r = state.config?.sstis_models?.[id]?.kp_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== id || !state.data) return;
      $('profile').value = 'kp_message';
      $('rootAtom').value = field === 'constructor' ? r.constructor_send_atom : r.properties[field];
      $('formula').value = 'reach';
      $('sameAtom').checked = true;
      $('withinDepth').checked = !['relay', 'compromised', 'construction_compromised'].includes(
        mode,
      );
      if (mode === 'construction_compromised') $('bound').value = '8';
      applyPreset();
      tab('model');
    });
    $('kpExampleList').append(b);
  }

  for (const [id, title, expected] of [
    ['sstis_kp_two_honest_joint', 'Two honest sessions: simultaneous first SENDs', 'SAT'],
    ['sstis_kp_relay_joint', 'Relay: simultaneous capture and replay blocked', 'UNSAT'],
    [
      'sstis_kp_relay_compromised_joint',
      'Compromised relay: same-step acquisition still blocked',
      'UNSAT',
    ],
  ]) {
    const b = el('button');
    b.append(
      el('span', title, 'example-name'),
      el('span', 'SSTIS · exact k=2 · ' + expected, 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const r = state.projectMeta[id]?.joint_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = 'sstis';
      await loadModel();
      if (current() !== id || !state.data) return;
      $('profile').value = 'kp_message';
      $('rootAtom').value = r.scheduler_atom;
      $('sameAtom').checked = true;
      $('formula').value = 'reach';
      $('bound').value = '2';
      $('withinDepth').checked = false;
      applyPreset();
      tab('model');
    });
    $('kpExampleList').append(b);
  }
  for (const [key, label, expected] of [
    ['not_everyone', 'All three know at this endpoint (test not E)', 'UNSAT'],
    ['not_distributed', 'Pooled observations establish disclosure (test not D)', 'UNSAT'],
    ['not_common', 'Disclosure is not common knowledge (test not C)', 'SAT'],
  ]) {
    const b = el('button');
    b.append(
      el('span', label, 'example-name'),
      el('span', 'A, B, I · distinct root and target · k=8 · ' + expected, 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const id = 'sstis_kp_compromised',
        r = state.config?.sstis_models?.[id]?.kp_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== id || !state.data) return;
      $('profile').value = 'kp_message';
      $('rootAtom').value = r.properties['A:Ta#1'];
      $('sameAtom').checked = false;
      $('targetAtom').value = r.properties['I:Ta#1'];
      $('formula').value = key;
      $('groupSelect').value = 'ABI';
      $('bound').value = '8';
      $('withinDepth').checked = false;
      $('methodSelect').value = 'finite';
      applyPreset();
      tab('model');
    });
    $('kpExampleList').append(b);
  }
  for (const [id, title, k, engine, expected, agent] of [
    [
      'sstis_kpp_wmf_one_protected',
      'WMF: intruder cannot derive protected session key',
      2,
      'sstiis',
      'UNSAT',
      'I',
    ],
    ['sstis_kpp_wmf_disclosed', 'WMF: disclosed KAS exposes session key', 2, 'sstiis', 'SAT', 'I'],
    ['sstis_kpp_wmf_two_joint', 'WMF: server knows its received key', 4, 'sstis', 'SAT', 'S'],
    [
      'sstis_kpp_yahalom_disclosed',
      'Yahalom: disclosed KAS exposes session key',
      10,
      'sstiis',
      'SAT',
      'I',
    ],
    [
      'sstis_kpp_sp2sp_disclosed',
      'SP2SP: disclosed A private key exposes K_B',
      6,
      'sstiis',
      'SAT',
      'I',
    ],
  ]) {
    const b = el('button');
    b.append(
      el('span', title, 'example-name'),
      el('span', engine.toUpperCase() + ' · k=' + k + ' · ' + expected, 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const r = state.projectMeta[id]?.kp_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = engine;
      await loadModel();
      if (current() !== id || !state.data) return;
      $('profile').value = 'kp_message';
      $('rootAtom').value = r.properties[agent + ':' + r.secret];
      $('sameAtom').checked = true;
      $('formula').value = agent === 'S' ? 'know_s' : 'reach';
      $('groupSelect').value = agent === 'S' ? 'S' : 'AB';
      $('bound').value = String(k);
      $('withinDepth').checked = false;
      $('methodSelect').value = agent === 'S' ? 'finite' : 'auto';
      applyPreset();
      tab('model');
    });
    $('kpPolicyExampleList').append(b);
  }
  function renderCore() {
    const r = state.data?.full_core_experiment;
    $('corePanel').hidden = !r;
    const detail = $('coreDetails'),
      buttons = $('coreProperties');
    detail.replaceChildren();
    buttons.replaceChildren();
    if (!r) return;
    text(
      'corePolicy',
      {
        age: 'Both A and B check age only.',
        b_binding: 'A checks age; B also checks expected challenge identity.',
        both_binding: 'A and B both check age and expected challenge identity.',
      }[r.policy],
    );
    for (const [a, b] of [
      ['Scope', r.scope],
      ['Current response', r.current_terms[1]],
      ['Captured response', r.source_terms[1]],
      ['Current final message', r.current_terms[2]],
      ['Final message after old response', r.third_replay_term],
      [
        'Observations',
        'Local role control and decisions; optional decoded equality registers. Network and global agreement monitors hidden.',
      ],
    ]) {
      const tr = el('tr');
      tr.append(el('th', a), el('td', b));
      detail.append(tr);
    }
    for (const [key, label] of [
      ['a_matching', 'A accepts matching'],
      ['a_wrong', 'A accepts mismatching'],
      ['both_matching', 'Both accept matching'],
      ['both_wrong', 'Both accept mismatching'],
      ['b_binding_reject', 'B rejects mismatch'],
      ['a_binding_reject', 'A rejects mismatch'],
    ]) {
      const b = el('button', label + ' · ' + r.properties[key]);
      b.addEventListener('click', () => {
        if (state.busy || state.loading) return;
        $('formula').value = 'reach';
        $('rootAtom').value = r.properties[key];
        $('sameAtom').checked = true;
        applyPreset();
      });
      buttons.append(b);
    }
  }
  for (const [policy, label, field, formula, expected] of [
    ['age', 'Both accept wrong-session challenges', 'both_wrong', 'reach', 'SAT'],
    ['b_binding', 'B prevents wrong-session completion', 'both_wrong', 'reach', 'UNSAT'],
    ['b_binding', 'B rejects mismatching final challenge', 'b_binding_reject', 'reach', 'SAT'],
    ['both_binding', 'A rejects mismatching response', 'a_binding_reject', 'reach', 'SAT'],
    [
      'age',
      'A cannot distinguish its matching acceptance',
      'a_matching',
      'not_know_good',
      'compare profiles (native UNKNOWN possible)',
    ],
  ]) {
    const b = el('button');
    b.append(
      el('span', label, 'example-name'),
      el('span', expected + ' · SSTIIS · k=20', 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const id = 'sstis_full_core_' + policy,
        r = state.config?.sstis_models?.[id]?.full_core_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = id;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      $('profile').value = 'core_decision';
      $('bound').value = 20;
      $('rootAtom').value = r.properties[field];
      $('formula').value = formula;
      $('sameAtom').checked = true;
      applyPreset();
      tab('model');
    });
    $('coreExampleList').append(b);
  }
  const cases = [
    ['Reach first SEND', 'EF(p1)', 'SAT', 'reach'],
    ['Agent A knows', 'EF(p1 & K[A](p1))', 'SAT', 'know_good'],
    ['Agent B knows', 'EF(p1 & K[B](p1))', 'UNSAT', 'know_b'],
    ['Everyone knows', 'EF(p1 & E[A,B](p1))', 'UNSAT', 'everyone'],
    ['Pooled knowledge', 'EF(p1 & D[A,B](p1))', 'SAT', 'distributed'],
  ];
  $('examplesBtn').addEventListener('click', () => $('examplesDialog').showModal());
  for (const [title, formula, expected, key] of cases) {
    const b = el('button');
    b.append(
      el('span', title + ' · expected ' + expected, 'example-name'),
      el('span', formula, 'example-expr'),
    );
    b.addEventListener('click', async () => {
      $('examplesDialog').close();
      $('modelSelect').value = 'sstis_sp2sp';
      $('engineSelect').value = 'tis';
      await loadModel();
      $('bound').value = 2;
      $('formula').value = key;
      $('profile').value = 'role_flags';
      $('groupSelect').value = 'AB';
      applyPreset();
      tab('model');
      status('Example loaded. Expected ' + expected + ' at k=2; run verification.');
    });
    $('exampleList').append(b);
  }
  for (const [policy, label, field, modal, expected] of [
    [
      'age',
      'Honest acceptance and replay in one model',
      'matched_accept_atom',
      'not_know_good',
      'SAT / UNSAT across profiles',
    ],
    [
      'age',
      'Wrong-session acceptance with age-only policy',
      'mismatched_accept_atom',
      'reach',
      'SAT',
    ],
    [
      'binding',
      'Wrong-session acceptance with challenge binding',
      'mismatched_accept_atom',
      'reach',
      'UNSAT',
    ],
    ['binding', 'Fresh replay rejected by binding', 'binding_reject_atom', 'reach', 'SAT'],
  ]) {
    const b = el('button');
    b.append(
      el('span', label + ' · ' + expected, 'example-name'),
      el('span', 'SSTIIS · k=16', 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const model = 'sstis_mixed_replay_' + policy,
        r = state.config?.sstis_models?.[model]?.mixed_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = model;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== model || !state.data) return;
      $('rootAtom').value = r.properties[field];
      $('profile').value = 'mixed_decision';
      $('formula').value = modal;
      $('sameAtom').checked = true;
      applyPreset();
      tab('model');
      status(
        'Mixed experiment loaded. ' +
          (modal === 'reach' ? 'Run verification.' : 'Use Compare decoded challenge visibility.'),
      );
    });
    $('mixedExampleList').append(b);
  }
  for (const [mode, label, field, expected] of [
    ['honest', 'Honest response control', 'matched_accept_atom', 'SAT'],
    ['honest', 'Honest control: wrong-session acceptance', 'mismatched_accept_atom', 'UNSAT'],
    [
      'weak',
      'Replay: wrong-session acceptance under age-only policy',
      'mismatched_accept_atom',
      'SAT',
    ],
    ['weak', 'Replay: stale response rejected', 'stale_reject_atom', 'SAT'],
    ['binding', 'Replay: wrong-session acceptance with binding', 'mismatched_accept_atom', 'UNSAT'],
    ['binding', 'Replay: fresh but wrong-session response rejected', 'binding_reject_atom', 'SAT'],
  ]) {
    const b = el('button');
    b.append(
      el('span', label + ' · expected ' + expected, 'example-name'),
      el('span', 'SSTIIS · k=16', 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const model = 'sstis_replay_' + mode,
        r = state.config?.sstis_models?.[model]?.replay_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = model;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== model || !state.data) return;
      $('rootAtom').value = r.properties[field];
      $('profile').value = 'role_status';
      $('formula').value = 'reach';
      $('sameAtom').checked = true;
      applyPreset();
      tab('model');
      status('Replay experiment loaded. Expected ' + expected + ' at k=16; run verification.');
    });
    $('replayExampleList').append(b);
  }
  {
    const b = el('button');
    b.append(
      el('span', 'Replay: does A know its own acceptance?', 'example-name'),
      el('span', 'Compare local decision visibility · SSTIIS · k=16', 'example-expr'),
    );
    b.addEventListener('click', async () => {
      const model = 'sstis_replay_weak',
        r = state.config?.sstis_models?.[model]?.replay_experiment;
      if (!r) return;
      $('examplesDialog').close();
      $('modelSelect').value = model;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      if (current() !== model || !state.data) return;
      $('rootAtom').value = r.local_decision_properties.accept_atom;
      $('profile').value = 'role_flags';
      $('formula').value = 'not_know_good';
      $('sameAtom').checked = true;
      applyPreset();
      tab('model');
      status('Loaded a local-decision knowledge query. Use Compare local decision visibility.');
    });
    $('replayExampleList').append(b);
  }
  for (const [model, label, atom, expected, profile, formula] of [
    ['sstis_timing_control', 'Control: A freshness check can pass', 'p69', 'SAT', 'role_status'],
    ['sstis_timing_control', 'Control: A freshness check can reject', 'p70', 'SAT', 'role_status'],
    ['sstis_timing_stale_a', 'Stale A challenge: rejection', 'p70', 'SAT', 'role_status'],
    ['sstis_timing_stale_a', 'Stale A challenge: freshness passes', 'p69', 'UNSAT', 'role_status'],
    ['sstis_timing_stale_b', 'Stale B challenge: rejection', 'p73', 'SAT', 'role_status'],
    ['sstis_timing_stale_b', 'Stale B challenge: freshness passes', 'p72', 'UNSAT', 'role_status'],
    [
      'sstis_timing_control',
      'Without decision observation: A may not know',
      'p70',
      'SAT',
      'role_flags',
      'EF(p70 & ~K[A](p70))',
    ],
    [
      'sstis_timing_control',
      'With decision observation: A cannot be uncertain',
      'p70',
      'UNSAT',
      'role_status',
      'EF(p70 & ~K[A](p70))',
    ],
  ]) {
    const b = el('button');
    b.append(
      el('span', label + ' · expected ' + expected, 'example-name'),
      el('span', formula || `EF(${atom})`, 'example-expr'),
    );
    b.addEventListener('click', async () => {
      if (!state.config?.models?.[model]) return;
      $('examplesDialog').close();
      $('modelSelect').value = model;
      $('engineSelect').value = 'sstiis';
      await loadModel();
      $('rootAtom').value = atom;
      $('profile').value = profile;
      $('formula').value = formula ? 'not_know_good' : 'reach';
      $('sameAtom').checked = true;
      applyPreset();
      tab('model');
      status('Timing experiment loaded. Expected ' + expected + '; run verification.');
    });
    $('timingExampleList').append(b);
  }
  $('openCompiledBtn').addEventListener('click', async () => {
    const id = activeScenario()?.compiled_model;
    if (id && state.config?.models?.[id]) {
      $('modelSelect').value = id;
      await loadModel();
      tab('model');
    }
  });
  $('guidedBtn').addEventListener('click', loadClockComparison);
  $('clockExampleBtn').addEventListener('click', loadClockComparison);
  $('modelSelect').addEventListener('change', () => loadModel());
  $('engineSelect').addEventListener('change', () => loadModel({ preserve: true }));
  $('scenarioSelect').addEventListener('change', scenarioChanged);
  $('scenarioViewBtn').addEventListener('click', () => tab('protocol'));
  $('profile').addEventListener('change', () => {
    if (!clockProfiles.has($('profile').value)) $('quantum').value = 'exact';
    renderAgents();
    validateFormula(false);
    updateControls();
  });
  $('quantum').addEventListener('change', updateControls);
  ['formula', 'rootAtom', 'targetAtom', 'sameAtom', 'groupSelect'].forEach((id) =>
    $(id).addEventListener('change', applyPreset),
  );
  $('typedFormula').addEventListener('input', () => {
    state.typed = true;
    state.lastParsed = null;
    state.interpretVersion++;
    text('formulaFeedback', 'Edited. Validate or run to check supported syntax.');
    text('formulaPreview', $('typedFormula').value);
    text('englishExplanation', 'Formula changed; awaiting validation.');
    $('llmText').hidden = true;
    updateControls();
  });
  $('withinDepth').addEventListener('change', () => validateFormula(false));
  $('interpretBtn').addEventListener('click', () => validateFormula(false));
  $('llmExplainBtn').addEventListener('click', () => {
    if (
      confirm(
        'Send the validated formula and its English proposition descriptions to the configured LLM service? No full protocol file is sent.',
      )
    )
      validateFormula(true);
  });
  $('componentFilter').addEventListener('change', populateAutomata);
  $('automatonSelect').addEventListener('change', () => {
    state.zoom = 1;
    drawSelected();
  });
  $('fitBtn').addEventListener('click', fitGraph);
  $('zoomIn').addEventListener('click', () => {
    state.zoom = Math.min(2.5, state.zoom * 1.2);
    drawSelected();
  });
  $('zoomOut').addEventListener('click', () => {
    state.zoom = Math.max(0.25, state.zoom / 1.2);
    drawSelected();
  });
  $('propertyFilter').addEventListener('input', renderProperties);
  $('runBtn').addEventListener('click', () => perform(false));
  $('runTop').addEventListener('click', () => perform(false));
  $('compareBtn').addEventListener('click', () => perform(true));
  $('compareStatusBtn').addEventListener('click', () => perform('status'));
  $('compareMixedBtn').addEventListener('click', () => perform('mixed'));
  $('clearResults').addEventListener('click', () => {
    if (state.busy) return;
    state.history = [];
    state.selectedRun = -1;
    renderResults();
    pill($('resultPill'), 'idle', 'Not run');
  });
  $('exportBtn').addEventListener('click', exportExperiment);
  $('saveAB').addEventListener('click', () =>
    download('protocol.ab', state.data.source_files.ab, 'text/plain'),
  );
  $('saveJSON').addEventListener('click', () =>
    download('interpretations.json', state.data.source_files.interpretations),
  );
  $('reloadBtn').addEventListener('click', async () => {
    try {
      await refreshCatalog(current());
      await loadModel();
    } catch (e) {
      status(e.message, true);
    }
  });
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !document.querySelector('dialog[open]')) {
      e.preventDefault();
      if (!$('pane-dbm').hidden) {
        if (!$('dbmRun').disabled) $('dbmRun').click();
      } else perform(false);
    }
  });
  dbmUI = window.createDBMWorkbench?.({
    current,
    state,
    activeScenario,
    tab,
    request,
    refreshCatalog,
  });
  (async () => {
    try {
      await refreshCatalog();
      const params = new URLSearchParams(location.search),
        requested = params.get('model');
      $('modelSelect').value =
        requested && Object.hasOwn(state.config.models, requested)
          ? requested
          : state.config.models.sstis_sp2sp
            ? 'sstis_sp2sp'
            : 'sp2sp';
      await loadModel();
      if (params.get('view') === 'dbm' && state.data) tab('dbm');
    } catch (e) {
      state.loading = false;
      $('healthDot').className = 'error';
      text('healthTitle', 'Backend offline');
      status(e.message, true);
      updateControls();
    }
  })();
})();
