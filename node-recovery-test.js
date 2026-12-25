'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {prepare} = require('./apply')
const {capabilities,recoveryFor} = require('./recovery-support')
const {search} = require('./engine')

for (const ext of ['js','ts']) {
  const filename = 'pricing.' + ext, spec = 'pricing.test.' + ext
  const folder = path.join(__dirname, ext+'-demo')
  const base = Object.fromEntries([filename,spec].map(n=>[n,fs.readFileSync(path.join(folder,n),'utf8')]))
  const live = {...base,[filename]:base[filename].replace('>= 500','> 500')}
  const points = [base,live].map((files,id)=>({files,id,segment:0}))
  const {kind,strategy} = recoveryFor(live)

  test(ext+' recovery rejects gaps, changed tests and mixed snapshots before executing code',async()=>{
    assert.equal(kind,'node')
    assert.equal(capabilities(base).nodeTestable,true)
    assert.equal(capabilities({[filename]:''}).nodeTestable,false)
    assert.throws(()=>recoveryFor({...base,'extra.py':''}), /one language/)
    assert.throws(()=>recoveryFor({...base,['other.spec.'+ext]:''}),/test/)
    const run = ()=>assert.fail('Runner called before validating history')
    for (const [patch,reason] of [
      [{segment:1}, /gap/],
      [{id:4}, /gap/],
      [{files:{...live,[spec]:base[spec]+'// new test'}}, /Tests changed/],
      [{files:{...live,['more.'+ext]:''}}, /files changed/]
    ]) {
      await assert.rejects(search([points[0],{...points[1],...patch}],run,undefined,undefined,strategy),reason)
    }
  })

  test(ext+' preview cannot be verified by a changed test identity or an unstable second pass',async()=>{
    const fail = {status:'fail',tests:['boundary'],failed:['boundary']}
    const pass = {status:'pass',tests:['boundary'],failed:[]}
    for (const other of [fail,{...pass,tests:['unrelated']}]) {
      const results = [fail,fail,pass,pass,pass,other]
      const verdict = await search(points,async()=>results.shift(),undefined,undefined,strategy)
      assert.equal(results.length,0)
      assert.equal(verdict.files,undefined)
      assert.ok(verdict.log.some(line=>line.includes('rejected on run 2')))
    }
  })

  test(ext+' apply protects tests, checks the current files and restores on failed verification',async t=>{
    const dir = fs.mkdtempSync(path.join(os.tmpdir(),'ct-apply-'))
    t.after(()=>fs.rmSync(dir,{recursive:true,force:true,maxRetries:3}))
    const root = path.join(dir,'src'), storage = path.join(dir,'store')
    fs.mkdirSync(root)
    for (const [n,text] of Object.entries(live)) fs.writeFileSync(path.join(root,n),text)
    assert.throws(()=>prepare(root,live,base,storage),/Invalid/)
    assert.throws(()=>prepare(root,live,{...live,[spec]:'changed'},storage,kind),/outside the tests/)
    const tx = prepare(root,live,base,storage,kind)
    await assert.rejects(tx.apply(async()=>false),/Original restored/)
    assert.equal(fs.readFileSync(path.join(root,filename),'utf8'),live[filename])
    const stale = prepare(root,live,base,storage,kind)
    fs.appendFileSync(path.join(root,spec),'// another edit')
    await assert.rejects(stale.apply(async()=>true),/changed since preview/)
    assert.equal(fs.readFileSync(path.join(root,filename),'utf8'),live[filename])
  })
}
