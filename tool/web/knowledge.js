/* TimeSec-K finite-S5 explanatory appendix: exact finite S5 model evaluation, not NTA/SMT.
   Everything presented as a verdict comes from /api/group. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  if (!$('klGraph')) return;
  const state = {
    scenario: 'relay',
    group: 'AB',
    world: 'w0',
    clock: 'exact',
    operator: 'E',
    polarity: 'positive',
    expression: '',
    serial: 0,
  };
  const opNames = {
    K_A: 'individual knowledge of A',
    K_B: 'individual knowledge of B',
    E: 'everyone knows',
    D: 'distributed knowledge',
    C: 'common knowledge',
  };
  const modalSemantics = {
    K_A: "Accessible worlds share agent A's observed clock reading.",
    K_B: "Accessible worlds share agent B's receipt observation.",
    E: 'Union of the individual indistinguishability classes: each agent must know.',
    D: 'Intersection of individual indistinguishability classes: knowledge obtained by pooling observations.',
    C: 'Reflexive transitive closure of the union: any finite chain of A/B indistinguishability steps.',
  };
  const coords = { w0: [103, 106], w1: [330, 84], w2: [638, 135], w3: [385, 279] };
  const NS = 'http://www.w3.org/2000/svg';
  const esc = (text) =>
    String(text ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    );
  const activeExpression = () =>
    state.expression.trim() ||
    `${state.polarity === 'negative' ? '!' : ''}${state.operator}(accepted)`;
  const opLabel = (op) => (op.startsWith('K_') ? `K${op.slice(-1)}` : `${op}G`);
  const setPressed = (selector, attribute, value) =>
    document.querySelectorAll(selector).forEach((el) => {
      const yes = el.dataset[attribute] === value;
      el.classList.toggle('active', yes);
      el.setAttribute('aria-pressed', String(yes));
    });
  function updateSelection() {
    setPressed('[data-kl-op]', 'klOp', state.operator);
    setPressed('[data-kl-world]', 'klWorld', state.world);
    setPressed('[data-kl-clock]', 'klClock', state.clock);
    setPressed('[data-kl-polarity]', 'klPolarity', state.polarity);
    $('klScenario').value = state.scenario;
    $('klGroup').value = state.group;
    $('klExpression').value = state.expression;
    $('klFormula').textContent = activeExpression();
  }
  function svgEl(tag, attrs, parent, content) {
    const el = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([name, val]) => el.setAttribute(name, String(val)));
    if (content !== undefined) el.textContent = String(content);
    if (parent) parent.appendChild(el);
    return el;
  }
  function renderGraph(data) {
    const svg = $('klGraph');
    svg.replaceChildren();
    const focused = data.expression_result.details;
    const accessible = new Set(focused?.worlds || [state.world]);
    const pathSteps = focused?.path || [];
    const pathKeys = new Set(pathSteps.map((x) => [x.from, x.to].sort().join(':') + ':' + x.agent));
    const failed = new Set(focused?.counterexamples || []);
    svgEl(
      'text',
      { x: 35, y: 27, class: 'kl-graph-watermark' },
      svg,
      'FINITE EPISTEMIC MODEL / 4 WORLDS',
    );
    svgEl('path', { d: 'M31,42 H729', class: 'kl-graph-rule' }, svg);
    const arcs = svgEl('g', { class: 'kl-edge-group' }, svg);
    for (const edge of data.edges) {
      const a = coords[edge.from],
        b = coords[edge.to];
      let mx = (a[0] + b[0]) / 2,
        my = (a[1] + b[1]) / 2;
      const dx = b[0] - a[0],
        dy = b[1] - a[1],
        length = Math.max(1, Math.hypot(dx, dy));
      const offset = edge.agent === 'A' ? -26 : 28;
      mx += (-dy / length) * offset;
      my += (dx / length) * offset;
      const key = [edge.from, edge.to].sort().join(':') + ':' + edge.agent;
      const highlight = pathKeys.has(key);
      const connected = accessible.has(edge.from) && accessible.has(edge.to);
      svgEl(
        'path',
        {
          d: `M${a[0]} ${a[1]} Q${mx} ${my} ${b[0]} ${b[1]}`,
          class: `kl-edge kl-edge-${edge.agent.toLowerCase()}${highlight ? ' on-path' : connected ? ' in-scope' : ''}`,
        },
        arcs,
      );
      if (highlight) {
        svgEl(
          'text',
          { x: mx, y: my - 8, class: 'kl-path-letter', 'text-anchor': 'middle' },
          arcs,
          edge.agent,
        );
      }
    }
    const circles = svgEl('g', {}, svg);
    for (const entry of data.worlds) {
      const [x, y] = coords[entry.id];
      const selected = entry.id === state.world;
      const group = svgEl(
        'g',
        {
          class: `kl-graph-world${selected ? ' selected' : ''}${failed.has(entry.id) ? ' falsifies' : ''}${accessible.has(entry.id) ? ' accessible' : ''}`,
          role: 'button',
          tabindex: '0',
          'aria-label': `${entry.id}. ${entry.accepted ? 'accepted' : 'not accepted'}. Select this world.`,
          'data-world': entry.id,
        },
        circles,
      );
      svgEl('circle', { cx: x, cy: y, r: 47, class: 'kl-world-outer' }, group);
      if (selected) svgEl('circle', { cx: x, cy: y, r: 52, class: 'kl-world-halo' }, group);
      svgEl('circle', { cx: x, cy: y, r: 36, class: 'kl-world-inner' }, group);
      svgEl(
        'text',
        { x, y: y + 4, 'text-anchor': 'middle', class: 'kl-world-label' },
        group,
        entry.id,
      );
      svgEl(
        'text',
        { x, y: y + 65, 'text-anchor': 'middle', class: 'kl-world-truth' },
        group,
        entry.accepted ? 'ACCEPTED' : 'NOT ACCEPTED',
      );
      group.addEventListener('click', () => {
        state.world = entry.id;
        refresh();
      });
      group.addEventListener('keydown', (evt) => {
        if (evt.key === 'Enter' || evt.key === ' ') {
          evt.preventDefault();
          state.world = entry.id;
          refresh();
        }
      });
    }
    svgEl(
      'text',
      { x: 34, y: 335, class: 'kl-graph-watermark' },
      svg,
      'SOLID = R_A   /   DASHED = R_B',
    );
    svgEl(
      'text',
      { x: 725, y: 335, class: 'kl-graph-watermark', 'text-anchor': 'end' },
      svg,
      'SELECTED: ' + state.world.toUpperCase(),
    );
  }
  function renderVerdict(data) {
    const result = data.expression_result;
    const details = result.details;
    const holds = result.holds;
    const negated = state.expression.trim()
      ? /^\s*[!~¬]/.test(state.expression)
      : state.polarity === 'negative';
    const v = $('klVerdict');
    v.classList.toggle('kl-true', holds);
    v.classList.toggle('kl-false', !holds);
    const headline = holds
      ? 'TRUE AT ' + state.world.toUpperCase()
      : 'FALSE AT ' + state.world.toUpperCase();
    let interpretation = 'Truth evaluated by exact finite Kripke semantics.';
    if (details) {
      const op = result.operator;
      interpretation = `${opNames[op] || op}: ${modalSemantics[op] || ''}`;
    }
    v.innerHTML = `<span class="kl-verdict-symbol">${holds ? '⊨' : '⊭'}</span><div><span class="mono">${esc(activeExpression())} / ${esc(data.scenario_label)}</span><strong>${esc(headline)}</strong><p>${esc(interpretation)}</p></div>`;
    if (details) {
      const witnesses = details.counterexamples;
      const path = details.path;
      const scope = details.worlds;
      let message = `<div class="kl-proof-row"><span>ACCESSIBLE</span><strong>${scope.map(esc).join(' · ')}</strong></div>`;
      message += `<div class="kl-proof-row"><span>VIOLATES INNER FORMULA</span><strong>${witnesses.length ? witnesses.map(esc).join(' · ') : 'none'}</strong></div>`;
      if (path.length)
        message += `<div class="kl-proof-row kl-path-row"><span>SHORTEST C-WITNESS PATH</span><strong>${esc(state.world)} ${path
          .map((step) => '—' + step.agent + '→ ' + step.to)
          .map(esc)
          .join(' ')}</strong></div>`;
      if (witnesses.length)
        message += `<p class="kl-proof-explanation">Witness: <b>${esc(witnesses[0])}</b> satisfies the observation relation but falsifies the inner formula. Therefore the positive knowledge statement fails and its classical negation holds.</p>`;
      else
        message +=
          '<p class="kl-proof-explanation">Every accessible world satisfies the inner formula. The positive knowledge statement holds and its classical negation is false.</p>';
      $('klProof').innerHTML = message;
    } else {
      $('klProof').innerHTML =
        `<div class="kl-proof-row"><span>TRUTH AT ALL FOUR WORLDS</span><strong>${Object.entries(
          result.truth_by_world,
        )
          .map(([k, v]) => esc(k) + ': ' + (v ? 'T' : 'F'))
          .join(
            ' / ',
          )}</strong></div><p class="kl-proof-explanation">The expression contains Boolean composition or nesting. Its result is evaluated recursively at every reachable world.</p>`;
    }
  }
  function renderMatrix(data) {
    let html =
      '<div class="kl-matrix-head"><span>MODALITY</span><span>KNOWS φ</span><span>¬ KNOWS φ</span><span>ACCESSIBLE</span></div>';
    for (const op of ['K_A', 'K_B', 'E', 'D', 'C']) {
      const r = data.results[op];
      const selected = op === state.operator;
      html += `<button class="kl-matrix-row${selected ? ' active' : ''}" type="button" data-kl-matrix="${op}" aria-label="Select ${opNames[op]}"><span class="kl-matrix-name"><strong>${esc(opLabel(op))}</strong><small>${esc(opNames[op])}</small></span><span class="${r.holds ? 'kl-yes' : 'kl-no'}">${r.holds ? 'TRUE' : 'FALSE'}</span><span class="${r.negated_holds ? 'kl-yes' : 'kl-no'}">${r.negated_holds ? 'TRUE' : 'FALSE'}</span><span class="kl-matrix-worlds">${esc(r.worlds.join(', '))}</span></button>`;
    }
    $('klMatrix').innerHTML = html;
    document.querySelectorAll('[data-kl-matrix]').forEach((button) =>
      button.addEventListener('click', () => {
        state.operator = button.dataset.klMatrix;
        state.expression = '';
        refresh();
        $('klVerdict').scrollIntoView({
          behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
            ? 'auto'
            : 'smooth',
          block: 'center',
        });
      }),
    );
  }
  async function refresh() {
    updateSelection();
    const serial = ++state.serial;
    const params = new URLSearchParams({
      scenario: state.scenario,
      world: state.world,
      quantum: state.clock,
      group: state.group,
      operator: state.operator,
      polarity: state.polarity,
      expression: activeExpression(),
    });
    $('klVerdict').classList.add('kl-loading');
    try {
      const response = await fetch('/api/group?' + params.toString());
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Group knowledge request failed');
      if (serial !== state.serial) return;
      $('klDescription').textContent = data.description;
      renderGraph(data);
      renderVerdict(data);
      renderMatrix(data);
      $('klVerdict').classList.remove('kl-loading');
    } catch (error) {
      if (serial !== state.serial) return;
      $('klVerdict').classList.remove('kl-loading');
      $('klVerdict').innerHTML =
        `<span class="kl-verdict-symbol">!</span><div><span class="mono">CAN'T EVALUATE</span><strong>Check the formula</strong><p>${esc(error.message || String(error))}</p></div>`;
      $('klProof').innerHTML =
        '<p class="kl-proof-explanation">The original native SP2SP verification interface above is independent of this finite-model laboratory.</p>';
    }
  }
  document.querySelectorAll('[data-kl-world]').forEach((button) =>
    button.addEventListener('click', () => {
      state.world = button.dataset.klWorld;
      refresh();
    }),
  );
  document.querySelectorAll('[data-kl-clock]').forEach((button) =>
    button.addEventListener('click', () => {
      state.clock = button.dataset.klClock;
      refresh();
    }),
  );
  document.querySelectorAll('[data-kl-op]').forEach((button) =>
    button.addEventListener('click', () => {
      state.operator = button.dataset.klOp;
      state.expression = '';
      refresh();
    }),
  );
  document.querySelectorAll('[data-kl-polarity]').forEach((button) =>
    button.addEventListener('click', () => {
      state.polarity = button.dataset.klPolarity;
      state.expression = '';
      refresh();
    }),
  );
  $('klScenario').addEventListener('change', () => {
    state.scenario = $('klScenario').value;
    refresh();
  });
  $('klGroup').addEventListener('change', () => {
    state.group = $('klGroup').value;
    refresh();
  });
  $('klEvaluate').addEventListener('click', () => {
    state.expression = $('klExpression').value.trim();
    refresh();
  });
  $('klExpression').addEventListener('keydown', (evt) => {
    if (evt.key === 'Enter') {
      state.expression = evt.currentTarget.value.trim();
      refresh();
    }
  });
  document.querySelectorAll('[data-kl-example]').forEach((button) =>
    button.addEventListener('click', () => {
      state.expression = button.dataset.klExample;
      refresh();
    }),
  );
  $('klClear').addEventListener('click', () => {
    state.expression = '';
    refresh();
  });
  refresh();
})();
