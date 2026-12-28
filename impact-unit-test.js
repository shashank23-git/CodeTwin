'use strict'
const assert=require('node:assert/strict')
const {reviewChanges}=require('./impact')

const suite=(failed=[],tests=['delivery','coupon','member'])=>({
  status:failed.length?'fail':'pass',tests,failed
})
const before=suite(['coupon','member'])
const replay=suite(['delivery','member'])
const updated=suite(['member'],['member','coupon','new'])
const points=[
  {id:2,segment:1,files:{'lib/fee.ts':'old','tests/fee.spec.tsx':'original'}},
  {id:3,segment:1,files:{'lib/fee.ts':'new','tests/fee.spec.tsx':'revised'},origin:'Human (manual)',
    manualLabel:true,claude:{tool:'Edit',lines:['Outside scope']}}
]
const quiet=()=>{}
async function test(){
  const expect=[before,replay,updated], copies=[]
  const result=await reviewChanges(points,async files=>{
    copies.push(Object.values(files))
    return expect.shift()
  },{},quiet)
  assert.deepEqual(copies,[['old','original'],['new','original'],['new','revised']])
  assert.equal(result.status,'masked')
  assert.deepEqual(result.regressions,['delivery'])
  assert.deepEqual(result.masked,['delivery'])
  assert.deepEqual(result.existing,['member'])
  assert.deepEqual(result.fixed,['coupon'])
  assert.deepEqual(result.added,['new'])
  assert.deepEqual(result.removed,['delivery'])
  assert.doesNotMatch(result.lines.join('\n'),/Outside scope|Claude/)
  assert.match(result.lines.join('\n'),/Human \(manual\)/)
  // Invalid, incomplete or inconsistent discovery cannot count as a pass.
  for(const bad of [null,suite([],[]),suite([],['member']),suite([],['member','member','coupon']),
      suite(['missing']),{...suite(),status:'incomplete'},{...suite(['delivery']),status:'pass'}]){
    const stages=[before,bad,suite()]
    const review=await reviewChanges(points,async()=>stages.shift(),{},quiet)
    assert.equal(review.status,'incomplete')
    assert.deepEqual(review.masked,[])
  }
  for(const [source,tests] of [['Fee.java','FeeTest.java'],['fee.ts','fee.test.ts'],['fee.py','test_fee.py']]){
    const changes=points.map((p,i)=>({...p,files:{[source]:'same',[tests]:String(i)}}))
    let count=0
    const run=await reviewChanges(changes,async()=>{count++;return suite()},{},quiet)
    assert.equal(run.status,'review')
    assert.equal(count,2)
    assert.deepEqual(run.testEdits,[tests])
  }
  let calls=0
  const token={}
  await assert.rejects(reviewChanges(points,async()=>{
    calls++
    token.isCancellationRequested=true
    return suite()
  },token,quiet),/Cancelled/)
  assert.equal(calls,1)
  let stale=false
  await assert.rejects(reviewChanges(points,async()=>{
    stale=true
    calls++
    return suite()
  },{},()=>{if (stale) throw Error('Changed')}),/Changed/)
  assert.equal(calls,2)
  await assert.rejects(reviewChanges(points,async()=>{throw Error('timeout')},{},quiet),/Baseline tests.*timeout/)
  console.log('Impact checks passed: test replacements, original failures, manual attribution, cancellation and incomplete runs.')
}
test().catch(e=>{console.error(e);process.exitCode=1})
