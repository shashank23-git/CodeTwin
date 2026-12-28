'use strict'
const assert=require('node:assert/strict')
const {indexHistory,report,reminders}=require('./patterns')
const id='Checkout.test_boundary'
const suite='assert check(500) == 0'
const files=(bug,tests=suite)=>({'price.py':'free = total '+(bug?'>':'>=')+' 500','test_price.py':tests})
const run=(at,checkpoint,pass)=>({at,checkpoint,tests:[id],failed:pass?[]:[id],status:pass?'pass':'fail'})
const session=start=>({start,events:[
  {id:0,segment:0,files:files(false)},
  {id:1,segment:0,files:files(true),claude:{tool:'Edit',lines:['Changed price.py \u00b7 Outside scope']}},
  {id:2,segment:0,files:files(false),reason:'Verified recovery'}],
  runs:[run(start+1,0,true),run(start+2,1,false),run(start+3,2,true)]})
const a=session(100), b=session(200)
b.runs.pop()
const original=structuredClone([a,b])
const index=indexHistory([b,null,a])
const r=report(index)
assert.equal(r.summary.recurrences,1)
assert.equal(r.summary.claude,2)
assert.equal(r.summary.outside,2)
assert.equal(r.summary.open,1)
assert.match(r.lines.join('\n'),/>= 500 to > 500 before failures in 2 sessions/)
assert.match(r.lines.join('\n'),/Claude Edit outside scope in price.py preceded failures in 2 sessions/)
assert.match(r.lines.join('\n'),/immediately after a CodeTwin recovery/)
assert.match(r.lines.join('\n'),/Unreadable recordings skipped/)
assert.doesNotMatch(JSON.stringify(r),/assert check|free = total/)
assert.deepEqual([a,b],original)
const lookup=reminders(index)
assert.match(lookup(b,files(true),[id]).hint,/> 500 to >= 500/)
assert.equal(lookup(b,files(true,'new expectation'),[id]),undefined)
assert.equal(lookup(b,files(true),['unrelated']),undefined)
assert.equal(lookup({...b,runner:'jest'},files(true),[id]),undefined)

// A revised expectation or test runner cannot resolve the original failure.
for (const different of ['tests','runner']) {
  const other=session(300)
  other.runs=[run(301,0,true)]
  if (different==='runner') other.runner='other'
  else other.events[0].files=files(true,'revised')
  assert.equal(report(indexHistory([b,other])).summary.open,1)
}

for (const origin of ['Human (manual)','Unknown','AI (manual)']) {
  const manual=session(400)
  Object.assign(manual.events[1],{manualLabel:true,origin})
  const result=report(indexHistory([manual]))
  assert.equal(result.summary.outside,0)
  assert.equal(result.summary.claude,0)
  assert.equal(result.summary.manualAI,origin==='AI (manual)'?1:0)
}

const paused=session(500)
paused.events[1].segment=1
paused.events[2].segment=2
const gap=indexHistory([paused])
assert.equal(report(gap).links.length,0)
assert.equal(report(gap).summary.claude,0)
assert.equal(reminders(gap)(paused,files(true),[id]),undefined)

const unstable=session(600)
unstable.runs=[{...run(601,0,true),status:'incomplete'},run(602,1,false),
  {...run(603,1,true),skipped:[id]},run(604,1,false)]
const u=report(indexHistory([unstable]))
assert.equal(u.summary.claude,0)
assert.equal(u.summary.retries,1)
assert.equal(u.summary.recurrences,0)
assert.equal(u.summary.open,1)
assert.equal(report(indexHistory([{...a,example:true}])).groups.length,0)
console.log('Failure history passed: versions, recurring comparisons, manual labels, pauses, missing runs and privacy.')
