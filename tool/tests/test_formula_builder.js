const test = require('node:test'),
  assert = require('node:assert/strict');
const b = require('../web/formula_builder.js');
const c = b.catalog(
  [
    { atom: 'p76', description: 'Agent A binds Nonce#1' },
    { atom: 'p146', description: 'Agent B binds Nonce#1' },
    { atom: 'p54', description: 'Replay delivered in session 3' },
  ],
  ['A', 'B', 'I'],
);
const args = {
  property: 'p76',
  condition: 'p54',
  group: ['B', 'A'],
  observer: ['A'],
  other: ['B'],
};
const expected = {
  reach: 'EF(p76)',
  ignorance: 'EF((p54 & ~K[A](p76)))',
  everyone: 'EF((E[A,B](p76) & ~C[A,B](p76)))',
  distributed: 'EF((D[A,B](p76) & ~E[A,B](p76)))',
  nested: 'EF((p54 & K[A](K[B](p76))))',
  nested_ignorance: 'EF((p54 & ~K[A](K[B](p76))))',
  factivity: 'EF((K[A](p76) & ~p76))',
};
test('seven research patterns serialize exactly, sharing the target atom and group', () => {
  for (const [id, f] of Object.entries(expected))
    assert.equal(b.compile(b.pattern(id, args), c), f);
});
test('Boolean precedence and nested negation are explicit', () =>
  assert.equal(
    b.compile(
      b.not(
        b.binary(
          'or',
          b.atom('p76'),
          b.binary('and', b.atom('p54'), b.modal('D', ['I', 'A'], b.atom('p146'))),
        ),
      ),
      c,
    ),
    'EF(~(p76 | (p54 & D[A,I](p146))))',
  ));
test('unknown atom, missing selection and unknown operator rejected', () => {
  for (const n of [b.atom('p999'), b.atom(''), b.modal('EF', ['A'], b.atom('p76'))])
    assert.throws(() => b.compile(n, c));
});
test('invalid K group, duplicate, empty and undeclared agents rejected', () => {
  for (const g of [[], ['B', 'A'], ['A', 'A'], ['S']])
    assert.throws(() => b.compile(b.modal('K', g, b.atom('p76')), c));
  for (const g of [[], ['A', 'A'], ['S']])
    assert.throws(() => b.compile(b.modal('C', g, b.atom('p76')), c));
});
test('catalog is model-specific, not guessed from atom numbers', () => {
  assert.throws(() => b.catalog([], ['A']));
  assert.throws(() =>
    b.catalog(
      [
        { atom: 'p1', description: 'x' },
        { atom: 'p1', description: 'y' },
      ],
      ['A'],
    ),
  );
  assert.throws(() => b.catalog([{ atom: 'p1', description: 'x' }], ['X']));
  assert.equal(c.atoms.size, 3);
});
test('search by semantic terms retains existing selection', () => {
  assert.deepEqual(
    b.matching(c, 'nonce#1 Agent B', 'p76').map(([p]) => p),
    ['p76', 'p146'],
  );
  assert.deepEqual(
    b.matching(c, 'session 3', '').map(([p]) => p),
    ['p54'],
  );
});
test('builder depth and parser token budget are enforced', () => {
  let n = b.atom('p76');
  for (let i = 0; i < 8; i++) n = b.not(n);
  assert.throws(() => b.compile(n, c), /depth/);
  const balanced = (d) =>
    d === 1
      ? b.modal('C', ['A', 'B', 'I'], b.atom('p76'))
      : b.binary('and', balanced(d - 1), balanced(d - 1));
  assert.throws(() => b.compile(balanced(7), c), /token/);
});
test('descriptions retain derivability versus modal operators', () => {
  assert.equal(
    b.describe(b.modal('K', ['A'], b.atom('p76')), c),
    'Individual knowledge [A] (Agent A binds Nonce#1)',
  );
});
