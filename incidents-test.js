'use strict'

const assert = require('node:assert/strict')
const { summarize } = require('./incidents')
const A = 'checkout.Pricing.test_boundary'
const B = 'checkout.Member.test_boundary'
function run(at, checkpoint, failed = [A], tests = [A]) {
  return { at, checkpoint, tests, failed, status: failed.length ? 'fail' : 'pass' }
}

const sessions = [
  { start: 20, runs: [run(24, 3), run(21, 1), run(22, 2, [])] },
  { start: 10, runs: [run(13, 2), run(12, 1)] }
]
const original = structuredClone(sessions)
assert.deepEqual(summarize(sessions), [
  { test: A, attempts: [
    { start: 10, checkpoint: 1, at: 12 },
    { start: 10, checkpoint: 2, at: 13 },
    { start: 20, checkpoint: 1, at: 21 }
  ], resolved: { start: 20, checkpoint: 2, at: 22 } },
  { test: A, attempts: [{ start: 20, checkpoint: 3, at: 24 }], resolved: null }
])
assert.deepEqual(sessions, original)

const unresolved = summarize([{ start: 0, runs: [
  run(1, 1), run(2, 2, [], [B]),
  ...['incomplete', 'unknown', 'skipped'].map(status => ({ ...run(3, 3, []), status })),
  { ...run(4, 4, []), skipped: [A] }, { ...run(5, 5, []), unknown: [A] },
  run(6, 6, [B]), run(7, 7, [], [A, A]), { ...run(8, 8, []), failed: undefined },
  run(9, 9)
] }])
assert.deepEqual(unresolved, [{ test: A, attempts: [
  { start: 0, checkpoint: 1, at: 1 }, { start: 0, checkpoint: 9, at: 9 }
], resolved: null }])

const mixed = summarize([
  { start: 1, runs: [run(5, 3, [B], [A, B]), run(5, 2, [A, B], [A, B])] },
  { start: 2, runs: [run(4, 1)] }
])
assert.equal(mixed.length, 2)
assert.equal(mixed[0].attempts.length, 2)
assert.deepEqual(mixed[0].resolved, { start: 1, checkpoint: 3, at: 5 })
assert.equal(mixed[1].test, B)
assert.equal(mixed[1].attempts.length, 2)
assert.equal(mixed[1].resolved, null)
assert.deepEqual(summarize([{ start: 0 }, { start: 1, runs: [run(2, 0, [])] }]), [])
console.log('Passed incident grouping, recurrence, ordering, incomplete runs and independent tests.')
