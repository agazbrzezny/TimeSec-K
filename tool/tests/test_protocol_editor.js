// Pure client parser / serialization checks. Run with Node.js, no browser.
const assert = require('node:assert/strict');
const test = require('node:test');
const e = require('../web/protocol_editor.js');
const sample = require('../../examples/kp_three_sessions/binding_shape_request.json');
test('all known fields survive parsing', () =>
  assert.deepEqual(e.parsePolicy(JSON.stringify(sample.key_policy)), sample.key_policy));
test('duplicate members including escaped and nested keys rejected', () => {
  for (const t of ['{"x":1,"x":2}', '{"x":1,"\\u0078":2}', '{"x":{"y":1,"y":2}}'])
    assert.throws(() => e.parsePolicy(t), /Duplicate/);
});
test('unknown policy fields and wrong types rejected', () => {
  assert.throws(
    () => e.parsePolicy(JSON.stringify({ ...sample.key_policy, unknown: true })),
    /Unsupported/,
  );
  assert.throws(
    () => e.parsePolicy(JSON.stringify({ ...sample.key_policy, initial: [] })),
    /initial/,
  );
});
test('Alice-Bob variants and comments parsed without guessing', () => {
  const r = e.parseAB('# comment\n1: A -> B : {Nonce}KB\n\n2) B -> A : {Nonce}KA');
  assert.equal(r.length, 2);
  assert.equal(e.serializeRows(r), '1. A -> B : {Nonce}KB\n2. B -> A : {Nonce}KA\n');
  for (const t of ['2. A -> B : x', 'A -> A : x', 'bad line', 'Alice -> Bob : x'])
    assert.throws(() => e.parseAB(t));
});
test('session limits and roles match supported compiler scope', () => {
  const rows = e.parseAB(sample.ab);
  assert.equal(e.validateRows(rows, 'active', 3).size, 2);
  assert.throws(() => e.validateRows([...rows, ...rows], 'active', 3), /12 session-steps/);
  assert.throws(() => e.validateRows(rows, 'joint', 3), /Joint/);
});
test('slot bounds and duplicates do not silently repair inputs', () => {
  assert.doesNotThrow(() => e.checkSlots(sample.key_policy, 3, 3));
  assert.throws(() => e.checkSlots(sample.key_policy, 2, 3), /outside/);
  assert.throws(
    () => e.checkSlots({ ...sample.key_policy, binding_relays: ['3:4'] }, 3, 3),
    /outside/,
  );
  assert.throws(
    () =>
      e.uniqueMap(
        [
          ['A', 1],
          ['A', 2],
        ],
        'Keys',
      ),
    /duplicate/,
  );
});
test('no default secret key or nonce generation invented', () => {
  const p = e.freshPolicy();
  assert.deepEqual(p.inverses, {});
  assert.deepEqual(p.extra_generation, {});
  assert.deepEqual(p.initial, { A: [], B: [], I: [] });
  assert.equal(p.target_term, '');
});
