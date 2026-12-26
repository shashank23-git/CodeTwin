'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {runNode} = require('./node-worker')
const {capabilities,recoveryFor} = require('./recovery-support')
const {projectSettings,verifyProject,runners} = require('./npm-project')
const {scopeReport} = require('./scope-report')
const {planNode} = require('./node-replay')
const source='src/checkout/Delivery.tsx', suite='tests/delivery.spec.tsx'
const base = Object.fromEntries([source,suite].map(n=>[n,fs.readFileSync(path.join(__dirname,'react-demo',n),'utf8')]))
const faulty = {...base,[source]:base[source].replace('return 0;', 'return enabled ? 50 : 0;').replace('>= 500','> 500')}
const later = {...base,[source]:faulty[source].replace('const fee = total', 'const fee = member || total')}
const points = [base,faulty,later].map((files,id)=>({files,id,segment:0}))

test('npm discovery reads metadata only and rejects a changed runner or lock',t=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'ct-npm-'))
  t.after(()=>fs.rmSync(root,{recursive:true,force:true,maxRetries:3}))
  const manifest=path.join(root,'package.json')
  assert.deepEqual(runners(root),['auto'])
  fs.writeFileSync(manifest, JSON.stringify({scripts:{test:'exit 99'},devDependencies:{jest:'29',vitest:'3'}}))
  assert.deepEqual(runners(root),['auto'])
  const dep=path.join(root,'node_modules','jest')
  fs.mkdirSync(dep,{recursive:true})
  const meta=path.join(dep,'package.json')
  fs.writeFileSync(meta,JSON.stringify({name:'jest',version:'29.7.0'}))
  assert.deepEqual(runners(root),['auto','jest'])
  assert.throws(()=>projectSettings(root,'test'))
  assert.throws(()=>projectSettings(root,'vitest'))
  const s=projectSettings(root,'jest')
  verifyProject(root,s)
  const lock=path.join(root,'package-lock.json')
  fs.writeFileSync(lock,'{}')
  assert.throws(()=>verifyProject(root,s),/changed/)
  const updated=projectSettings(root,'jest')
  fs.writeFileSync(meta,JSON.stringify({name:'jest',version:'30'}))
  assert.throws(()=>verifyProject(root,updated),/changed/)
})

test('React scope flags a component edit when only a coupon was requested',()=>{
  const {lines}=scopeReport(base,faulty,source+':coupon')
  assert.ok(lines.some(line=>line.includes(source+':Delivery')&&line.includes('Outside scope')),lines.join('\n'))
  assert.equal(capabilities(base).nodeTestable,false)
  for(const runner of ['jest','vitest']){
    assert.ok(capabilities(base,runner).nodeTestable)
    const {strategy}=recoveryFor(base,'python',null,{runner})
    strategy.validate(points)
    assert.throws(()=>strategy.validate([points[0],{...points[1],files:{...faulty,[suite]:'changed'}}]),/Tests changed/)
  }
  const plan=planNode(points,1)
  assert.equal(plan.length,2)
  const option=plan.find(p=>p.skip.function==='Delivery')
  assert.equal(option.text,later[source].replace('> 500','>= 500'))
})

test('the built-in runner keeps duplicate test basenames in distinct folders',async()=>{
  const body="const test=require('node:test');const assert=require('node:assert/strict');test('price',()=>assert.equal(require('../../src/fee.js'),40))"
  const files={'src/fee.js':'module.exports = 40','tests/a/fee.test.js':body,'tests/b/fee.test.js':body}
  const result=await runNode(files)
  assert.deepEqual(result.tests,['tests/a/fee.test.js :: price','tests/b/fee.test.js :: price'])
  assert.equal(result.status,'pass')
})
