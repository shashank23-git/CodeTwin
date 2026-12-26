'use strict'
// Exercise the desktop JSON protocol and generated Claude commands in a disposable project.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn, execFileSync} = require('node:child_process')
const {setTimeout: delay} = require('node:timers/promises')

async function test() {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-languages-'))
  const root = path.join(temp, 'mixed project')
  const child = spawn(process.execPath, [path.join(__dirname, 'desktop-backend.js')], {
    windowsHide: true, cwd: __dirname, stdio: ['pipe', 'pipe', 'inherit'],
    env: {...process.env, CODETWIN_DESKTOP_DATA: path.join(temp, 'history')}
  })
  const closed = new Promise(resolve => child.once('close', resolve))
  const lines = readline.createInterface({input: child.stdout, crlfDelay: Infinity})
  const replies = lines[Symbol.asyncIterator]()
  let id = 0
  async function send(op, options = {}, refusal) {
    child.stdin.write(JSON.stringify({op, id: ++id, ...options}) + '\n')
    const timer = setTimeout(() => child.kill(), 30000)
    try {
      const {done, value} = await replies.next()
      assert.ok(!done, 'Desktop stopped during ' + op)
      const reply = JSON.parse(value)
      assert.equal(reply.id, id)
      assert.equal(reply.ok, !refusal, op + ' ' + (reply.error || 'unexpected success'))
      if (refusal) assert.match(reply.error, refusal)
      return reply.data
    } finally { clearTimeout(timer) }
  }
  async function observed(point, file, origin) {
    const end = Date.now() + 20000
    while (Date.now() < end) {
      const s = await send('state')
      assert.equal(s.state, 'recording', s.error)
      if (s.events[point]?.origin === origin) {
        assert.equal(s.events.length, point + 1)
        assert.deepEqual(s.events[point].changed, [file])
        return s.events[point]
      }
      await delay(150)
    }
    assert.fail('Missing ' + origin + ' checkpoint for ' + file)
  }

  const source = {
    'Pricing.java': 'class Pricing { int delivery(int total) { return total >= 500 ? 0 : 40; } }\n',
    'checkout.js': 'export function checkout(total) { return total; }\n',
    'src/coupon.ts': 'export function coupon(total: number): number { return total - 50; }\n',
    'tax.py': 'def tax(total):\n    return total * 0.1\n'
  }
  const names = Object.keys(source).sort()
  const save = file => fs.writeFileSync(path.join(root, file), source[file])
  try {
    fs.mkdirSync(path.join(root, 'src'), {recursive:true})
    names.forEach(save)
    for (const name of ['.env', 'notes.txt', 'settings.json', 'checkout.js.bak'])
      fs.writeFileSync(path.join(root, name), 'excluded')
    fs.mkdirSync(path.join(root, 'node_modules'))
    fs.writeFileSync(path.join(root, 'node_modules', 'hidden.ts'), '')
    fs.writeFileSync(path.join(root, 'large.java'), Buffer.alloc(128 * 1024 + 1, 32))
    assert.deepEqual((await send('list', {root})).files.sort(), names)
    for (const name of ['node_modules/hidden.ts', 'notes.txt', '../escape.js'])
      await send('start', {root, names: [name]}, /./)
    const initial = await send('start', {root, names})
    assert.equal(initial.pythonOnly, false)
    assert.deepEqual(initial.files, names)

    source['Pricing.java'] = source['Pricing.java'].replace('>= 500', '> 500')
    save('Pricing.java')
    await observed(1, 'Pricing.java', 'Unknown')
    const {diff} = await send('compare', {point: 1})
    assert.match(diff, /- .*total >= 500/)
    assert.match(diff, /\+ .*total > 500/)
    const review = await send('scope', {point: 1, scope: 'tax.py'})
    assert.match(review.lines.join('\n'), /Outside scope/)
    const label = await send('label', {point: 1, origin: 'Human'})
    assert.equal(label.events[1].origin, 'Human (manual)')

    source['checkout.js'] = source['checkout.js'].replace('return total;', 'return total + 40;')
    save('checkout.js')
    await observed(2, 'checkout.js', 'Unknown')
    assert.match((await send('compare', {point: 2})).diff, /total \+ 40/)

    // Send fixture events through the actual session hook programs.
    const {settings} = await send('claudeConnect', {approved: true, scope: 'checkout.js:checkout'})
    const {hooks} = JSON.parse(fs.readFileSync(settings, 'utf8'))
    const edit = {file_path: path.join(root, 'src', 'coupon.ts'), old_string: 'total - 50', new_string: 'total - 25'}
    function hook(phase) {
      const handler = hooks[phase].find(row => new RegExp(row.matcher).test('Edit')).hooks[0]
      const payload = {session_id: 'mixed', tool_use_id: 'edit-1', hook_event_name: phase,
        tool_name: 'Edit', tool_input: edit, cwd: root}
      execFileSync(handler.command, handler.args, {
        input: JSON.stringify(payload), cwd: root, timeout: 10000, windowsHide: true
      })
    }
    hook('PreToolUse')
    source['src/coupon.ts'] = source['src/coupon.ts'].replace(edit.old_string, edit.new_string)
    save('src/coupon.ts')
    hook('PostToolUse')
    const point = await observed(3, 'src/coupon.ts', 'AI · Claude')
    assert.equal(point.claude.tool, 'Edit')
    assert.match(point.claude.lines.join('\n'), /Outside scope/)
    assert.match((await send('compare', {point: 3})).diff, /total - 25/)

    for (const op of ['test', 'preview', 'exercise'])
      await send(op, {approved: true, name: 'tax.py', task: 'two_sum'}, /Python/i)
    const stopped = await send('stop')
    assert.equal(stopped.state, 'stopped')
    assert.equal(stopped.canApply, false)
    assert.equal(stopped.runs.length, 0)
    assert.ok(!fs.existsSync(settings))
    const reopened = await send('open', {root, start: initial.start})
    assert.equal(reopened.pythonOnly, false)
    assert.deepEqual(reopened.events, stopped.events)
    assert.equal(reopened.events[1].origin, 'Human (manual)')
    assert.deepEqual(reopened.events[3].claude, point.claude)
    assert.equal((await send('start', {root, names: ['tax.py']})).pythonOnly, true)
    await send('stop')
    for (const name of names) assert.equal(fs.readFileSync(path.join(root, name), 'utf8'), source[name])
    console.log('Mixed desktop passed: source selection, saved edits, scope, Claude, labels, execution limits and history.')
  } finally {
    child.stdin.end()
    const timer = setTimeout(() => child.kill(), 4000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
    fs.rmSync(temp, {recursive: true, force: true, maxRetries: 3})
  }
}

test().catch(error => { console.error(error); process.exitCode = 1 })
