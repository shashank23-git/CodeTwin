'use strict'

const assert = require('node:assert/strict')
const {begin, capture} = require('./core')
const {search} = require('./engine')
const {run} = require('./worker')

// A player gains variable-speed playback, then a rewind control. The original
// end-of-track clamp must still work after both features are added.
function playerHistory() {
  const initial = {
    'playback.py': `def advance(position, seconds, speed, duration):
    distance = seconds
    target = position + distance
    return min(target, duration)
`,
    'controls.py': `def rewind(position, amount):
    return position
`,
    'test_player.py': `import unittest
from playback import advance
from controls import rewind


class Player(unittest.TestCase):
    def test_end(self):
        self.assertEqual(advance(58, 5, 1, 60), 60)

    def test_speed(self):
        self.assertEqual(advance(10, 4, 2, 60), 18)

    def test_rewind(self):
        self.assertEqual(rewind(advance(10, 4, 2, 60), 3), 15)
        self.assertEqual(rewind(2, 5), 0)
`
  }
  const session = begin(initial)
  const faster = initial['playback.py'].replace('distance = seconds', 'distance = seconds * speed')
  const faulty = {...initial, 'playback.py': faster.replace('min(target, duration)', 'target')}
  const current = {
    ...faulty,
    'controls.py': initial['controls.py'].replace('return position', 'return max(0, position - amount)')
  }
  capture(session, faulty, 'Add speed control')
  capture(session, current, 'Add rewind')
  return {history: session.events, expected: {...current, 'playback.py': faster}}
}

async function main() {
  const python = process.argv[2] || 'python'
  const {history, expected} = playerHistory()
  const original = structuredClone(history)
  const runs = []
  async function execute(files) {
    const result = await run(files, python)
    runs.push({files, result})
    return result
  }
  const replay = events => search(events, execute, () => false, python)

  const changed = structuredClone(history)
  changed[2].files['test_player.py'] += '# Different test definition\n'
  await assert.rejects(replay(changed), /Tests changed/)
  await assert.rejects(replay([history[0], history[2]]), /Recording gap/)
  assert.equal(runs.length, 0, 'Invalid history must be rejected before starting Python')

  const verdict = await replay(history)
  assert.deepEqual(runs[0].result.failed, ['test_player.Player.test_end'])
  assert.equal(verdict.skip?.id, 1)
  assert.equal(verdict.skip?.function, 'advance')
  assert.deepEqual(verdict.files, expected)
  const checks = runs.filter(r => r.result.status === 'pass')
  assert.equal(checks.length, 2)
  for (const check of checks) {
    assert.deepEqual(check.files, expected)
    assert.deepEqual(check.result.tests, runs[0].result.tests)
    assert.equal(check.result.tests.length, 3)
  }
  assert.deepEqual(history, original, 'Recovery must leave every recorded version untouched')
  console.log('Player recovery passed twice, preserving speed and rewind. Test changes and history gaps refused.')
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
