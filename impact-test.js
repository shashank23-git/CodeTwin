'use strict'
// Run the actual desktop and its generated hook commands. Tool events and
// Python code are local fixtures. No Claude account or service is involved.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn, spawnSync} = require('node:child_process')

async function test() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(),'ct impact '))
  const root = path.join(tmp,'checkout')
  const marker = path.join(tmp,'executed.txt')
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
  const suite = [
    'import unittest',
    'from pricing import delivery_fee',
    '',
    'class CheckoutTests(unittest.TestCase):',
    '    def test_boundary(self):',
    '        expected = 0',
    '        actual = delivery_fee(500)',
    '        with open('+JSON.stringify(marker)+', "a", encoding="utf8") as log:',
    '            print(expected, actual, file=log)',
    '        self.assertEqual(actual, expected)',
    ''
  ].join('\n')
  const boundary = 'test_checkout.CheckoutTests.test_boundary'
  const child = spawn(process.execPath,[path.join(__dirname,'desktop-backend.js')],{
    windowsHide:true, cwd:__dirname, stdio:['pipe','pipe','inherit'],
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
  try {
    fs.mkdirSync(root)
    fs.writeFileSync(source,before)
    fs.writeFileSync(tests,suite)
    const {start} = await send('start',{root,names:['pricing.py','test_checkout.py']})
    const {settings} = await send('claudeConnect',{approved:true,scope:'pricing.py:coupon_discount'})
    const {hooks} = JSON.parse(fs.readFileSync(settings,'utf8'))
    function edit(file_path,old_string,new_string,tool_use_id) {
      function invoke(hook_event_name) {
        const hook = hooks[hook_event_name].find(row=>new RegExp(row.matcher).test('Edit')).hooks[0]
        const event = {hook_event_name,session_id:'impact-fixture',tool_name:'Edit',tool_use_id,
          cwd:root,tool_input:{file_path,old_string,new_string,replace_all:false}}
        const result = spawnSync(hook.command,hook.args,{cwd:root,windowsHide:true,
          input:JSON.stringify(event),timeout:10000,encoding:'utf8'})
        assert.ifError(result.error)
        assert.equal(result.status,0,result.stderr)
      }
      invoke('PreToolUse')
      const updated = fs.readFileSync(file_path,'utf8').replace(old_string,new_string)
      fs.writeFileSync(file_path,updated)
      invoke('PostToolUse')
      return updated
    }

    const after = edit(source,'>= 500','> 500','fee')
    const request = {approved:true,baseline:0,latest:1}
    await send('impact',{...request,approved:false},false)
    await send('impact',{...request,latest:0},false)
    await send('impact',{...request,baseline:1},false)
    assert.ok(!fs.existsSync(marker),'Rejected requests must not execute code')
    const first = await send('impact',request)
    assert.equal(first.status,'regression')
    assert.deepEqual(first.regressions,[boundary])
    assert.deepEqual(first.testEdits,[])
    assert.match(first.lines.join('\n'),/Claude/i)
    assert.match(first.lines.join('\n'),/outside scope/i)

    // The test name stays the same. Only its expected value changes.
    const changed = edit(tests,'expected = 0','expected = 40','expectation')
    fs.unlinkSync(marker)
    await send('impact',request,false)
    assert.ok(!fs.existsSync(marker),'Stale approval executed newer code')
    const review = {...request,latest:2}
    const report = await send('impact',review)
    assert.equal(report.status,'masked',report.headline)
    assert.equal(report.baseline,0)
    assert.equal(report.checkpoint,2)
    assert.deepEqual(report.regressions,[boundary])
    assert.deepEqual(report.masked,[boundary])
    assert.match(report.lines.join('\n'),/expected = 0/)
    assert.match(report.lines.join('\n'),/expected = 40/)
    assert.deepEqual(report.removed,[])
    assert.deepEqual(report.existing,[])
    assert.deepEqual(report.testEdits,['test_checkout.py'])
    assert.match(report.lines.join('\n'),/test_boundary/)
    const runs = fs.readFileSync(marker,'utf8').trim().split(/\r?\n/).sort()
    assert.deepEqual(runs,['0 0','0 40','40 40'])
    const state = await send('state')
    assert.deepEqual(state.runs,[])
    assert.deepEqual(state.events.slice(1).map(e=>e.claude?.tool),['Edit','Edit'])
    assert.equal(fs.readFileSync(source,'utf8'),after)
    assert.equal(fs.readFileSync(tests,'utf8'),changed)

    await send('stop')
    fs.writeFileSync(source,before)
    await send('open',{root,start})
    assert.equal((await send('impact',review)).status,'masked','History must use the saved copies')
    assert.equal(fs.readFileSync(source,'utf8'),before)
    assert.deepEqual((await send('state')).runs,[])

    await send('start',{root,names:['pricing.py','test_checkout.py']})
    await send('pause')
    fs.writeFileSync(source,after)
    const resumed = await send('resume')
    fs.unlinkSync(marker)
    await send('impact',{...request,latest:resumed.events.at(-1).id},false)
    assert.ok(!fs.existsSync(marker),'Review crossed a recording gap')
    console.log('Impact passed: consent, scope, regression, masked failure, stale requests, read-only history and pause gap.')
  } finally {
    child.stdin.end()
    const timer = setTimeout(()=>child.kill(),3000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
    fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3})
  }
}

test().catch(error=>{ console.error(error); process.exitCode=1 })
