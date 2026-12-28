'use strict'
// Two independent recordings of the same mistake. Generated Claude hooks and
// Python checks run locally against fixture files, without a Claude service.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn, spawnSync} = require('node:child_process')
const {setTimeout: delay} = require('node:timers/promises')

async function test() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(),'ct patterns '))
  const root = path.join(tmp,'checkout')
  const source = path.join(root,'pricing.py')
  const tests = path.join(root,'test_checkout.py')
  const before = [
    'def coupon_discount(coupon):',
    '    return 0',
    '',
    'def delivery_fee(subtotal):',
    '    return 0 if subtotal >= 500 else 40',
    ''
  ].join('\n')
  const after = before.replace('>= 500','> 500')
  const suite = [
    'import unittest',
    'from pricing import delivery_fee',
    '',
    'class CheckoutTests(unittest.TestCase):',
    '    def test_boundary(self):',
    '        self.assertEqual(delivery_fee(500), 0)',
    ''
  ].join('\n')
  const boundary = 'test_checkout.CheckoutTests.test_boundary'
  const project = {root,names:['pricing.py','test_checkout.py']}
  const approved = {approved:true}
  const child = spawn(process.execPath,[path.join(__dirname,'desktop-backend.js')],{
    cwd:__dirname,windowsHide:true,stdio:['pipe','pipe','inherit'],
    env:{...process.env,CODETWIN_DESKTOP_DATA:path.join(tmp,'history')}
  })
  const closed = new Promise(resolve=>child.once('close',resolve))
  const lines = readline.createInterface({input:child.stdout,crlfDelay:Infinity})
  const replies = lines[Symbol.asyncIterator]()
  let id = 0
  async function send(op,fields={},ok=true) {
    const timer = setTimeout(()=>child.kill(),45000)
    try {
      child.stdin.write(JSON.stringify({op,id:++id,...fields})+'\n')
      const {done,value} = await replies.next()
      assert.ok(!done,'Backend exited during '+op)
      const r = JSON.parse(value)
      assert.equal(r.id,id)
      assert.equal(r.ok,ok,op+' '+(r.error||'unexpected success'))
      if (!ok) assert.ok(r.error)
      return r.data
    } finally { clearTimeout(timer) }
  }
  async function waitFor(ready) {
    const deadline = Date.now()+20000
    let state
    do {
      state = await send('state')
      assert.equal(state.state,'recording',state.error)
      if (ready(state)) return state
      await delay(100)
    } while (Date.now()<deadline)
    assert.fail('Checkpoint or check timed out: '+JSON.stringify(state))
  }
  async function claudeEdit(start) {
    const {settings} = await send('claudeConnect',{approved:true,scope:'pricing.py:coupon_discount'})
    const {hooks} = JSON.parse(fs.readFileSync(settings,'utf8'))
    function invoke(hook_event_name) {
      const hook = hooks[hook_event_name].find(row=>new RegExp(row.matcher).test('Edit')).hooks[0]
      const event = {hook_event_name,cwd:root,session_id:'fixture-'+start,tool_name:'Edit',
        tool_use_id:'threshold',tool_input:{file_path:source,old_string:'>= 500',new_string:'> 500'}}
      const result = spawnSync(hook.command,hook.args,{cwd:root,windowsHide:true,
        input:JSON.stringify(event),timeout:10000,encoding:'utf8'})
      assert.ifError(result.error)
      assert.equal(result.status,0,result.stderr)
    }
    invoke('PreToolUse')
    fs.writeFileSync(source,after)
    invoke('PostToolUse')
    const state = await waitFor(s=>s.events[1]?.claude?.lines)
    assert.match(state.events[1].claude.lines.join('\n'),/Outside scope/)
  }
  try {
    fs.mkdirSync(root)
    fs.writeFileSync(source,before)
    fs.writeFileSync(tests,suite)
    const first = await send('start',project)
    assert.equal((await send('test',approved)).status,'pass')
    await claudeEdit(first.start)
    for (let attempt=0;attempt<2;attempt++)
      assert.deepEqual((await send('test',approved)).failed,[boundary])
    fs.writeFileSync(source,before)
    await waitFor(s=>s.events.at(-1).id===2)
    assert.equal((await send('test',approved)).status,'pass')
    await send('stop')

    const second = await send('start',project)
    assert.notEqual(second.start,first.start)
    await send('liveStart',{approved:true,mode:'tests',historyHints:true})
    await waitFor(s=>s.live?.status==='passed' && s.live.point===0)
    await claudeEdit(second.start)
    const current = await waitFor(s=>s.live?.status==='failed' && s.live.point===1)
    assert.match(current.live.message,/Previously fixed/)
    assert.match(current.live.hints[0],/pricing\.py.*> 500 to >= 500/)
    assert.deepEqual(current.runs.map(r=>r.status),['pass','fail'])

    await send('incidents',{approved:false},false)
    const report = await send('incidents',approved)
    const {summary,groups,links} = report
    const expected = {incidents:2,recurrences:1,retries:1,resolved:1,open:1,claude:2,manualAI:0,outside:2}
    for (const [key,value] of Object.entries(expected)) assert.equal(summary[key],value,key)
    assert.deepEqual(groups.map(g=>g.test),[boundary,boundary])
    assert.deepEqual(groups.map(g=>g.attempts.length),[2,1])
    assert.equal(groups[0].resolved.checkpoint,2)
    assert.equal(groups[1].resolved,null)
    const text = report.lines.join('\n')
    assert.match(text,/test_boundary/)
    assert.match(text,/pricing\.py/)
    assert.match(text,/Claude/)
    const fix = links.find(l=>l.start===first.start && l.before===1 && l.point===2)
    assert.ok(fix,'Missing link to the earlier fix')
    assert.ok(Number.isInteger(fix.line) && fix.line>=1 && report.lines[fix.line-1]?.trim())
    const ref = {start:fix.start,before:fix.before,point:fix.point}
    await send('incidentDiff',ref,false)
    await send('incidentDiff',{...ref,approved:true,point:99},false)
    const {diff} = await send('incidentDiff',{...ref,approved:true})
    assert.match(diff,/@@ pricing\.py/)
    assert.match(diff,/- .*subtotal > 500/)
    assert.match(diff,/\+ .*subtotal >= 500/)
    assert.deepEqual(await send('state'),current,'Reading an earlier fix changed the active recording')
    assert.equal(fs.readFileSync(source,'utf8'),after)
    assert.equal(fs.readFileSync(tests,'utf8'),suite)
    await send('liveStop')
    await send('liveStart',{approved:true,mode:'tests'})
    const privateRun=await waitFor(s=>s.live?.status==='failed')
    assert.doesNotMatch(privateRun.live.message,/Previously fixed/)
    assert.doesNotMatch(privateRun.live.hints.join(' '),/Open Incidents/)
    await send('stop')
    console.log('Patterns passed: retries, recurrence, Claude scope, live history hint and read-only fix link.')
  } finally {
    child.stdin.end()
    const timer = setTimeout(()=>child.kill(),3000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
    fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3})
  }
}

test().catch(error=>{ console.error(error); process.exitCode=1 })
