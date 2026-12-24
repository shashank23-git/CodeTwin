'use strict'
// Exercise the same JSON channel as desktop.py against real saves and Python tests.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const { spawn } = require('node:child_process')
const { setTimeout: delay } = require('node:timers/promises')
const fixture = require('./fixture.json')
const { checkout } = require('./example')

function backend(storage) {
  const child = spawn(process.execPath, [path.join(__dirname, 'desktop-backend.js')], {
    cwd: __dirname, windowsHide: true,
    env: { ...process.env, CODETWIN_DESKTOP_DATA: storage,
      CODETWIN_PYTHON: process.env.CODETWIN_PYTHON || 'python' }
  })
  const lines = readline.createInterface({ input: child.stdout, crlfDelay: Infinity })
  const replies = lines[Symbol.asyncIterator]()
  let id = 0, stderr = ''
  child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-4096) })
  child.stdin.on('error', error => { stderr += error.message })
  const closed = new Promise(resolve => child.once('close', resolve))
  async function send(op, fields = {}, expectSuccess = true) {
    const request = { id: ++id, op, ...fields }
    child.stdin.write(JSON.stringify(request) + '\n')
    const deadline = setTimeout(() => child.kill(), op === 'preview' ? 120000 : 45000)
    try {
      const { value, done } = await replies.next()
      assert.ok(!done, 'Backend exited during ' + op + ': ' + stderr)
      const reply = JSON.parse(value)
      assert.equal(reply.id, request.id, 'Mismatched response to ' + op)
      assert.equal(reply.ok, expectSuccess, op + ': ' + (reply.error || 'Unexpected success'))
      if (!expectSuccess) assert.ok(reply.error, 'Refusal must explain why')
      return reply.data
    } finally {
      clearTimeout(deadline)
    }
  }
  async function close() {
    child.stdin.end()
    const timeout = setTimeout(() => child.kill(), 2500)
    try { await closed } finally { clearTimeout(timeout); lines.close() }
  }
  return { send, close }
}

async function waitForSave(send, id) {
  const deadline = Date.now() + 20000
  while (Date.now() < deadline) {
    const { events, state } = await send('state')
    assert.equal(state, 'recording')
    if (events.length > id) {
      assert.equal(events.length, id + 1, 'Expected one new stable observation')
      assert.equal(events[id].id, id)
      assert.deepEqual(events[id].changed, ['pricing.py'])
      assert.equal(events[id].origin, 'Unknown')
      return
    }
    await delay(200)
  }
  assert.fail('No automatic checkpoint #' + id)
}

async function test() {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-desktop-'))
  const storage = path.join(temp, 'local history')
  const root = path.join(temp, 'sample project')
  const names = Object.keys(fixture).sort()
  const pricing = path.join(root, 'pricing.py')
  const versions = checkout(fixture, 'overlap').events
  const source = i => versions[i].files['pricing.py']
  const save = i => fs.writeFileSync(pricing, source(i))
  const checkBytes = expected => {
    for (const name of names) {
      const content = name === 'pricing.py' ? expected : fixture[name]
      assert.deepEqual(fs.readFileSync(path.join(root, name)), Buffer.from(content), name)
    }
  }
  let client
  try {
    fs.mkdirSync(root)
    fs.mkdirSync(storage)
    for (const name of names) fs.writeFileSync(path.join(root, name), fixture[name])
    client = backend(storage)
    let { send } = client
    assert.deepEqual((await send('list', { root })).files.slice().sort(), names)
    const initial = await send('start', { root, names })
    assert.equal(initial.events.length, 1)
    assert.equal(initial.state, 'recording')
    save(1)
    await waitForSave(send, 1)
    save(2)
    await waitForSave(send, 2)
    const scoped = await send('scope', { point: 1, scope: 'pricing.py:coupon_discount' })
    assert.ok(scoped.lines.some(x=>x.includes('Outside scope') && x.includes('delivery_fee')))
    const marked = await send('label', {point:1, origin:'AI'})
    assert.equal(marked.events[1].origin, 'AI (manual)')
    await send('test', {approved:false}, false)
    const checked = await send('test', {approved:true})
    assert.equal(checked.failed.length, 1)
    await send('incidents', {approved:false}, false)
    const first = await send('incidents', {approved:true})
    assert.equal(first.groups.length, 1)
    assert.equal(first.groups[0].resolved, null)
    await send('preview', { baseline: 0, approved: false }, false)
    checkBytes(source(2))
    const r = await send('preview', { baseline: 0, approved: true })
    assert.equal(r.verified, true, r.reason)
    assert.match(r.diff, /member or subtotal >= 500/)
    checkBytes(source(2))
    await send('apply', { approved: true })
    checkBytes(source(2).replace('subtotal > 500', 'subtotal >= 500'))
    const done = await send('incidents', {approved:true})
    assert.equal(done.groups[0].resolved.checkpoint, 3)
    await send('undo', { approved: true })
    checkBytes(source(2))
    const stopped = await send('stop')
    assert.equal(stopped.state, 'stopped')

    // A new process must load persisted checkpoints rather than an in-memory copy.
    await client.close()
    client = backend(storage)
    send = client.send
    await send('list', { root })
    const reopened = await send('open', { root, start: initial.start })
    assert.equal(reopened.state, 'stopped')
    assert.equal(reopened.events[1].origin, 'AI (manual)')
    assert.equal(reopened.start, initial.start)
    assert.deepEqual(reopened.events.map(e => e.id), stopped.events.map(e => e.id))
    await send('apply', { approved: true }, false)
    checkBytes(source(2))

    const second = await send('start', { root, names })
    assert.notEqual(second.start, initial.start)
    const paused = await send('pause')
    assert.equal(paused.state, 'paused')
    save(0)
    await delay(1600)
    assert.equal((await send('state')).events.length, paused.events.length)
    const resumed = await send('resume')
    assert.equal(resumed.state, 'recording')
    assert.equal(resumed.events.length, paused.events.length + 1)
    assert.ok(resumed.events.at(-1).segment > paused.events.at(-1).segment)
    checkBytes(source(0))
    await send('stop')
    await send('delete', {root,start:initial.start,approved:false}, false)
    await send('delete', {root,start:initial.start,approved:true})
    assert.deepEqual((await send('list',{root})).sessions,[second.start])
    checkBytes(source(0))
    console.log('Desktop passed: saved edits, consent, verified preview, Apply, Undo, restart, read-only history and pause gap.')
  } finally {
    if (client) await client.close()
    fs.rmSync(temp, { recursive: true, force: true, maxRetries: 3 })
  }
}
test().catch(error => { console.error(error); process.exitCode = 1 })
