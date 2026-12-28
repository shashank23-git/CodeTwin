'use strict'
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const os=require('node:os')
const {prepare}=require('./apply')
const {previewRepair,verifyRepair}=require('./repair')

const source='price.py', test='test_price.py'
const before={[source]:'before',[test]:'original'}
const after={[source]:'after',[test]:'latest'}
const events=[before,after].map((files,id)=>({id,files,segment:1,origin:'Unknown'}))
const strategy={
  validate:points=>assert.ok(points.every(p=>p.files[test]==='original')),
  plan:()=>[{skip:{id:1,name:source,line:1,function:'price'},text:'before'}]
}
const pass=t=>({tests:[t],failed:[],status:'pass'})
const fail=t=>({tests:[t],failed:[t],status:'fail'})

async function preview(outcomes,token={}) {
  return previewRepair(events,async files=>{
    if (files[test]==='original') return files[source]==='after'?fail('boundary'):pass('boundary')
    return outcomes.shift()
  },token,'python',strategy)
}

async function testRollback(proposal) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ct-repair-'))
  const root=path.join(dir,'project')
  try {
    fs.mkdirSync(root)
    for (const [name,text] of Object.entries(after)) fs.writeFileSync(path.join(root,name),text)
    for (const outcomes of [[fail('boundary')],[pass('boundary'),fail('member')],
                            [pass('boundary'),pass('changed')],[pass('wrong')]]) {
      const tx=prepare(root,after,proposal.files,path.join(dir,'private'))
      const order=['original','latest']
      await assert.rejects(tx.apply(async()=>{
        await verifyRepair(proposal,async files=>{
          assert.equal(fs.readFileSync(path.join(root,source),'utf8'),'before')
          assert.equal(files[source],'before')
          assert.equal(files[test],order.shift())
          return outcomes.shift()
        })
        return true
      }),/Original restored.*tests failed/)
      assert.equal(outcomes.length,0)
      for (const [name,text] of Object.entries(after))
        assert.equal(fs.readFileSync(path.join(root,name),'utf8'),text)
    }
  } finally { fs.rmSync(dir,{recursive:true,force:true,maxRetries:3}) }
}

async function main(){
  const ok=pass('member')
  const verified=await preview([ok,ok,ok])
  assert.ok(verified.verified)
  assert.equal(verified.files[test],'latest')
  assert.equal(verified.originalFiles[test],'original')
  await testRollback(verified)
  for (const changed of [fail('member'),pass('unexpected')]) {
    const unstable=await preview([ok,ok,changed])
    assert.equal(unstable.verified,false)
    assert.deepEqual(unstable.conflicts,[])
  }
  for (const invalid of [{...ok,status:'incomplete'}, {...ok,tests:[]}, {...ok,tests:['member','member']}])
    await assert.rejects(preview([ok,ok,invalid]),/incomplete/)
  await assert.rejects(preview([],{isCancellationRequested:true}),/Cancelled/)
  let fresh=true,calls=0
  await assert.rejects(previewRepair(events,async()=>{
    fresh=false
    calls++
    return ok
  },{},'python',strategy,()=>{if(!fresh)throw Error('Stale preview')}),/Stale/)
  assert.equal(calls,1)
  assert.deepEqual(after,{[source]:'after',[test]:'latest'})
  console.log('Repair guards passed: unstable and incomplete tests, cancellation, stale preview and rollback on either suite.')
}

main().catch(e=>{console.error(e);process.exitCode=1})
