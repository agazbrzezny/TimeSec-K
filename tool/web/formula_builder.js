/* Structured, model-scoped constructor for the existing DBM EF grammar. */
(function (root) {
  'use strict';
  const MAX_DEPTH = 8,
    MAX_TOKENS = 256;
  const OPS = {
    K: 'Individual knowledge',
    E: 'Everyone knows',
    D: 'Distributed knowledge',
    C: 'Common knowledge',
  };
  const PATTERNS = {
    reach: 'Reachability',
    ignorance: 'Possible ignorance under a condition',
    everyone: 'Everyone knows, but not common knowledge',
    distributed: 'Distributed, but not everyone knows',
    nested: 'Knowledge about another agent’s knowledge',
    nested_ignorance: 'Possible ignorance of another agent’s knowledge',
    factivity: 'Factivity check (expected UNSAT)',
  };
  function assert(ok, msg) {
    if (!ok) throw new Error(msg);
  }
  function catalog(rows, agents) {
    const atoms = new Map();
    for (const r of rows || []) {
      if (!/^p(?:0|[1-9][0-9]*)$/.test(r.atom) || typeof r.description !== 'string') continue;
      if (atoms.has(r.atom)) {
        assert(atoms.get(r.atom) === r.description, 'Conflicting proposition descriptions.');
        continue;
      }
      atoms.set(r.atom, r.description);
    }
    assert(atoms.size > 0, 'No declared propositions in the selected model.');
    assert(
      Array.isArray(agents) &&
        agents.length > 0 &&
        agents.every((a) => ['A', 'B', 'I', 'S'].includes(a)) &&
        new Set(agents).size === agents.length,
      'Unsupported observation agent list.',
    );
    return { atoms, agents: [...agents] };
  }
  const atom = (value) => ({ kind: 'atom', value: value || '' });
  const not = (child) => ({ kind: 'not', child });
  const binary = (kind, left, right) => ({ kind, left, right });
  const modal = (op, group, child) => ({ kind: 'modal', op, group: [...group], child });
  function pattern(
    id,
    { property = '', condition = '', group = [], observer = [], other = [] } = {},
  ) {
    const p = () => atom(property),
      c = () => atom(condition);
    switch (id) {
      case 'reach':
        return p();
      case 'ignorance':
        return binary('and', c(), not(modal('K', observer, p())));
      case 'everyone':
        return binary('and', modal('E', group, p()), not(modal('C', group, p())));
      case 'distributed':
        return binary('and', modal('D', group, p()), not(modal('E', group, p())));
      case 'nested':
        return binary('and', c(), modal('K', observer, modal('K', other, p())));
      case 'nested_ignorance':
        return binary('and', c(), not(modal('K', observer, modal('K', other, p()))));
      case 'factivity':
        return binary('and', modal('K', observer, p()), not(p()));
      default:
        throw new Error('Unknown pattern.');
    }
  }
  function compile(tree, ctx) {
    function visit(n, depth) {
      assert(
        n && typeof n === 'object' && depth <= MAX_DEPTH,
        'Expression depth exceeds the builder limit (8).',
      );
      switch (n.kind) {
        case 'atom':
          assert(ctx.atoms.has(n.value), 'Choose a declared proposition for every atom.');
          return n.value;
        case 'not':
          return '~' + visit(n.child, depth + 1);
        case 'and':
        case 'or':
          return (
            '(' +
            visit(n.left, depth + 1) +
            (n.kind === 'and' ? ' & ' : ' | ') +
            visit(n.right, depth + 1) +
            ')'
          );
        case 'modal':
          assert(Object.hasOwn(OPS, n.op), 'Unknown epistemic operator.');
          assert(
            Array.isArray(n.group) &&
              n.group.length > 0 &&
              new Set(n.group).size === n.group.length &&
              n.group.every((a) => ctx.agents.includes(a)),
            'Choose declared, distinct observers.',
          );
          assert(
            n.op !== 'K' || n.group.length === 1,
            'Individual knowledge K requires exactly one observer.',
          );
          return (
            n.op +
            '[' +
            ctx.agents.filter((a) => n.group.includes(a)).join(',') +
            '](' +
            visit(n.child, depth + 1) +
            ')'
          );
        default:
          throw new Error('Unknown expression node.');
      }
    }
    const body = visit(tree, 1),
      f = 'EF(' + body + ')';
    const tokens = f.match(/p[0-9]+|EF|[KEDC]|[A-Za-z][A-Za-z0-9_]*|[~&|(),\[\]]/g) || [];
    assert(
      tokens.length <= MAX_TOKENS && f.length <= 8192,
      'Formula exceeds the DBM parser token limit (256).',
    );
    return f;
  }
  function describe(n, ctx) {
    switch (n.kind) {
      case 'atom':
        return ctx.atoms.get(n.value) || 'Unselected proposition';
      case 'not':
        return 'NOT (' + describe(n.child, ctx) + ')';
      case 'and':
      case 'or':
        return (
          '(' +
          describe(n.left, ctx) +
          (n.kind === 'and' ? ' AND ' : ' OR ') +
          describe(n.right, ctx) +
          ')'
        );
      case 'modal':
        return (
          OPS[n.op] +
          ' [' +
          (n.group.join(', ') || 'choose observers') +
          '] (' +
          describe(n.child, ctx) +
          ')'
        );
      default:
        return 'Incomplete expression';
    }
  }
  function matching(ctx, query, selected) {
    const words = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    return [...ctx.atoms].filter(([p, d]) => {
      const hay = (p + ' ' + d).toLowerCase();
      return (
        p === selected ||
        words.every((w) =>
          /^[a-z]$/.test(w) ? hay.split(/[^a-z0-9_]+/).includes(w) : hay.includes(w),
        )
      );
    });
  }
  function create({ getContext, onApply }) {
    const $ = (id) => document.getElementById(id);
    const el = (tag, text, cls) => {
      const e = document.createElement(tag);
      if (text !== undefined) e.textContent = String(text);
      if (cls) e.className = cls;
      return e;
    };
    const opt = (v, t) => {
      const e = el('option', t);
      e.value = v;
      return e;
    };
    const label = (title, control) => {
      const e = el('label', title);
      e.append(control);
      return e;
    };
    let ctx = null,
      snapshot = null,
      tree = null,
      settings = null;
    const dialog = $('fbDialog');
    function select(items, value) {
      const s = el('select');
      s.append(...items.map(([v, t]) => opt(v, t)));
      s.value = value;
      return s;
    }
    function chooseAtom(title, value, onChange) {
      const box = el('div', undefined, 'fb-atom-picker'),
        search = el('input');
      search.type = 'search';
      search.placeholder = 'Filter by meaning, term, session or atom';
      search.setAttribute('aria-label', 'Filter ' + title.toLowerCase());
      const list = el('select');
      list.setAttribute('aria-label', title);
      list.dataset.fbRole = 'atom';
      const desc = el('small', undefined, 'muted fb-description');
      function populate() {
        const found = matching(ctx, search.value, value);
        list.replaceChildren(
          opt('', 'Choose a proposition…'),
          ...found.map(([p, d]) => opt(p, p + ' · ' + d)),
        );
        list.value = value;
        desc.textContent = ctx.atoms.get(value) || `${found.length} matching propositions`;
      }
      search.oninput = populate;
      list.onchange = () => {
        value = list.value;
        onChange(value);
        populate();
        preview();
      };
      populate();
      box.append(label(title, search), list, desc);
      return box;
    }
    function observers(title, value, onChange, multi) {
      const box = el('div', undefined, 'fb-observers');
      box.append(el('div', title, 'fb-label'));
      if (!multi) {
        const s = select(
          [['', 'Choose an observer…'], ...ctx.agents.map((a) => [a, a])],
          value[0] || '',
        );
        s.setAttribute('aria-label', title);
        s.onchange = () => {
          onChange(s.value ? [s.value] : []);
          preview();
        };
        box.append(s);
      } else {
        const group = el('div', undefined, 'fb-checks');
        for (const a of ctx.agents) {
          const check = el('input');
          check.type = 'checkbox';
          check.checked = value.includes(a);
          check.setAttribute('aria-label', title + ' ' + a);
          check.onchange = () => {
            const chosen = [...group.querySelectorAll('input:checked')].map((x) => x.value);
            onChange(chosen);
            preview();
          };
          check.value = a;
          const l = el('label', undefined, 'check');
          l.append(check, document.createTextNode(a));
          group.append(l);
        }
        box.append(group);
      }
      return box;
    }
    function patternFields() {
      const id = $('fbPattern').value,
        host = $('fbFields');
      host.replaceChildren();
      $('fbTree').hidden = id !== 'custom';
      $('fbPromote').hidden = id === 'custom';
      host.hidden = id === 'custom';
      $('fbPatternNote').textContent =
        id === 'custom'
          ? 'Build a Boolean / epistemic expression. One outer EF is always supplied.'
          : 'Each occurrence of the chosen proposition is reused exactly, including under negation.';
      if (id === 'custom') {
        renderTree();
        return;
      }
      host.append(
        chooseAtom('Proposition of interest', settings.property, (v) => (settings.property = v)),
      );
      if (['ignorance', 'nested', 'nested_ignorance'].includes(id))
        host.append(
          chooseAtom('Reachable condition', settings.condition, (v) => (settings.condition = v)),
        );
      if (['everyone', 'distributed'].includes(id))
        host.append(
          observers('Group of observers', settings.group, (v) => (settings.group = v), true),
        );
      if (['ignorance', 'nested', 'nested_ignorance', 'factivity'].includes(id))
        host.append(
          observers('Observer', settings.observer, (v) => (settings.observer = v), false),
        );
      if (['nested', 'nested_ignorance'].includes(id))
        host.append(
          observers('Inner observer', settings.other, (v) => (settings.other = v), false),
        );
    }
    function node(n, replace, depth, path) {
      const box = el('section', undefined, 'fb-node');
      box.dataset.depth = String(depth);
      const row = el('div', undefined, 'fb-node-heading');
      row.append(el('span', path, 'fb-label'));
      const types = [
        ['atom', 'Proposition'],
        ['not', 'NOT'],
        ['and', 'AND'],
        ['or', 'OR'],
        ['modal', 'Epistemic operator'],
      ];
      const type = select(depth >= MAX_DEPTH ? types.slice(0, 1) : types, n.kind);
      type.setAttribute('aria-label', path + ' type');
      type.onchange = () => {
        const k = type.value;
        let next;
        // A type switch is an explicit replacement, not a reinterpretation of a previous atom.
        if (k === 'atom') next = atom();
        else if (k === 'not') next = not(atom());
        else if (k === 'modal') next = modal('K', [], atom());
        else next = binary(k, atom(), atom());
        replace(next);
        renderTree();
        preview();
      };
      row.append(type);
      box.append(row);
      if (n.kind === 'atom')
        box.append(chooseAtom(path + ' proposition', n.value, (v) => (n.value = v)));
      if (n.kind === 'modal') {
        const op = select(
          Object.entries(OPS).map(([v, d]) => [v, v + ' · ' + d]),
          n.op,
        );
        op.setAttribute('aria-label', path + ' operator');
        op.onchange = () => {
          n.op = op.value;
          n.group = [];
          renderTree();
          preview();
        };
        box.append(
          label('Operator', op),
          observers(path + ' observers', n.group, (v) => (n.group = v), n.op !== 'K'),
        );
      }
      if (n.kind === 'not' || n.kind === 'modal')
        box.append(node(n.child, (v) => (n.child = v), depth + 1, path + ' / operand'));
      if (n.kind === 'and' || n.kind === 'or')
        box.append(
          node(n.left, (v) => (n.left = v), depth + 1, path + ' / left'),
          node(n.right, (v) => (n.right = v), depth + 1, path + ' / right'),
        );
      return box;
    }
    function renderTree() {
      $('fbTree').replaceChildren(node(tree, (v) => (tree = v), 1, 'Expression'));
    }
    function expression() {
      return $('fbPattern').value === 'custom' ? tree : pattern($('fbPattern').value, settings);
    }
    function preview() {
      try {
        const n = expression(),
          f = compile(n, ctx);
        $('fbPreview').textContent = f;
        $('fbMeaning').textContent =
          'There exists an eligible reachable world where ' + describe(n, ctx) + '.';
        $('fbError').textContent = '';
        $('fbApply').disabled = false;
        $('fbPromote').disabled = false;
        return f;
      } catch (e) {
        $('fbPreview').textContent = 'Incomplete expression';
        $('fbMeaning').textContent = 'Select all required propositions and observers.';
        $('fbError').textContent = e.message;
        $('fbApply').disabled = true;
        $('fbPromote').disabled = true;
        return null;
      }
    }
    function open() {
      try {
        snapshot = getContext();
        assert(snapshot, 'Select a supported compiled model.');
        ctx = catalog(snapshot.properties, snapshot.agents);
        tree = atom();
        settings = { property: '', condition: '', group: [], observer: [], other: [] };
        $('fbModel').textContent =
          snapshot.label +
          ' · ' +
          ctx.atoms.size +
          ' declared propositions · ' +
          ctx.agents.join(', ');
        $('fbPattern').replaceChildren(
          ...Object.entries(PATTERNS).map(([v, t]) => opt(v, t)),
          opt('custom', 'Custom expression tree'),
        );
        $('fbPattern').value = 'reach';
        patternFields();
        preview();
        dialog.showModal();
      } catch (e) {
        return e.message;
      }
      return null;
    }
    $('fbPattern').onchange = () => {
      patternFields();
      preview();
    };
    $('fbPromote').onclick = () => {
      try {
        const n = expression();
        compile(n, ctx);
        tree = n;
        $('fbPattern').value = 'custom';
        patternFields();
        preview();
      } catch (e) {
        $('fbError').textContent = e.message;
      }
    };
    $('fbCancel').onclick = () => dialog.close();
    $('fbClose').onclick = () => dialog.close();
    $('fbForm').onsubmit = (e) => {
      e.preventDefault();
      const f = preview();
      if (!f) return;
      const now = getContext();
      if (!now || now.key !== snapshot.key) {
        $('fbError').textContent =
          'The selected model or scenario changed. Cancel and reopen the constructor.';
        $('fbApply').disabled = true;
        return;
      }
      onApply(f, snapshot.key);
      dialog.close();
    };
    // Avoid accidentally dispatching the global Ctrl/Command+Enter verification shortcut in a draft.
    dialog.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        e.stopPropagation();
      }
    });
    return { open };
  }
  const api = {
    catalog,
    atom,
    not,
    binary,
    modal,
    pattern,
    compile,
    describe,
    matching,
    create,
    MAX_DEPTH,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.TimeSecFormulaBuilder = api;
})(typeof window === 'undefined' ? null : window);
