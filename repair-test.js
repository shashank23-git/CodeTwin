'use strict'
// Drive the desktop through its normal protocol with a real Python project.
// A fixture log distinguishes the repair from both the original and latest code.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn} = require('node:child_process')

async function test() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(),'ct repair '))
  const root = path.join(tmp,'checkout')
  const source = path.join(root,'pricing.py')
  const tests = path.join(root,'test_checkout.py')
  const marker = path.join(tmp,'checks.txt')
  const before = [
    'def delivery_fee(subtotal, member=False):',
    '    free = subtotal >= 500',
    '    return 0 if free else 40',
    ''
  ].join('\n')
  const broken = before.replace('>= 500','> 500')
  const latest = broken.replace('free = subtotal','free = member or subtotal')
  const repaired = latest.replace('> 500','>= 500')
  const suite = (name, assertion) => [
    'import unittest',
    'from pricing import delivery_fee',
    '',
    'class CheckoutTests(unittest.TestCase):',
    '    def test_'+name+'(self):',
    '        fee = delivery_fee(500)',
    '        member = delivery_fee(300, True)',
    '        with open('+JSON.stringify(marker)+', "a", encoding="utf8") as log:',
    '            print("'+name+'", fee, member, file=log)',
    '        self.assertEqual('+assertion+')',
    ''
  ].join('\n')
  const original = suite('boundary','fee, 0')
  const incompatible = suite('boundary','fee, 40')
  const compatible = suite('membership','member, 0')
  const boundary = 'test_checkout.CheckoutTests.test_boundary'
  const membership = 'test_checkout.CheckoutTests.test_membership'
  const approved = {approved:true}
  const child = spawn(process.execPath,[path.join(__dirname,'desktop-backend.js')],{
    windowsHide:true, cwd:__dirname, stdio:['pipe','pipe','inherit'],
    env:{...process.env,CODETWIN_DESKTOP_DATA:path.join(tmp,'history')}
  })
  const closed = new Promise(resolve=>child.once('close',resolve))
  const lines = readline.createInterface({input:child.stdout,crlfDelay:Infinity})
  const replies = lines[Symbol.asyncIterator]()
  let id = 0
  async function send(op,fields={},ok=true) {
    const timer = setTimeout(()=>child.kill(),op==='repair'?120000:45000)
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
  function checkDisk(code,suite) {
    assert.equal(fs.readFileSync(source,'utf8'),code)
    assert.equal(fs.readFileSync(tests,'utf8'),suite)
  }
  async function save(file,text) {
    fs.writeFileSync(file,text)
    const state = await send('checkpoint')
    return {approved:true,baseline:0,latest:state.events.at(-1).id}
  }
  try {
    fs.mkdirSync(root)
    fs.writeFileSync(source,before)
    fs.writeFileSync(tests,original)
    await send('start',{root,names:['pricing.py','test_checkout.py']})
    await save(source,broken)
    await save(source,latest)
    const first = await save(tests,incompatible)
    assert.equal((await send('impact',first)).status,'masked')
    fs.unlinkSync(marker)
    await send('repair',{...first,approved:false},false)
    assert.ok(!fs.existsSync(marker),'Declined repair executed project code')
    const blocked = await send('repair',first)
    assert.equal(blocked.checkpoint,first.latest)
    assert.equal(blocked.verified,false)
    assert.equal(blocked.canApply,false)
    assert.ok(blocked.conflicts.includes(boundary),blocked.reason)
    assert.match(blocked.diff,/member or subtotal >= 500/)
    assert.doesNotMatch(blocked.diff,/test_checkout\.py/)
    await send('apply',approved,false)
    checkDisk(latest,incompatible)

    // The new suite no longer covers the boundary but does require later work.
    const second = await save(tests,compatible)
    fs.unlinkSync(marker)
    await send('repair',first,false)
    assert.ok(!fs.existsSync(marker),'Stale approval executed new tests')
    const impact = await send('impact',second)
    assert.equal(impact.status,'masked')
    assert.deepEqual(impact.removed,[boundary])
    assert.deepEqual(impact.added,[membership])
    fs.unlinkSync(marker)
    const result = await send('repair',second)
    assert.equal(result.verified,true,result.reason)
    assert.equal(result.canApply,true)
    assert.deepEqual(result.conflicts,[])
    assert.deepEqual(result.originalTests,[boundary])
    assert.deepEqual(result.tests,[membership])
    assert.match(result.diff,/member or subtotal >= 500/)
    assert.doesNotMatch(result.diff,/test_checkout\.py/)
    // Only the proposed repair gives both the shopper and the member free delivery.
    const runs = fs.readFileSync(marker,'utf8').trim().split(/\r?\n/)
    for (const name of ['boundary','membership']) {
      assert.ok(runs.filter(row=>row===name+' 0 0').length>=2,'Missing repeat verification for '+name)
    }
    checkDisk(latest,compatible)
    const applied = await send('apply',approved)
    assert.deepEqual(applied.events.at(-1).changed,['pricing.py'])
    checkDisk(repaired,compatible)
    await send('undo',approved)
    checkDisk(latest,compatible)
    await send('pause')
    const resumed = await send('resume')
    fs.unlinkSync(marker)
    await send('repair',{...second,latest:resumed.events.at(-1).id},false)
    assert.ok(!fs.existsSync(marker),'Repair crossed a recording gap')
    checkDisk(latest,compatible)
    console.log('Repair passed: conflicting tests, dual verification, membership preserved, Apply, Undo and stale requests.')
  } finally {
    child.stdin.end()
    const timer = setTimeout(()=>child.kill(),3000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
    fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3})
  }
}

test().catch(error=>{ console.error(error); process.exitCode=1 })
