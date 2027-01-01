'use strict'
const assert = require('node:assert/strict')
const {LiveReview,projectFeedback,exerciseFeedback} = require('./live-review')
const before={id:0,files:{'fee.js':'return total >= 500','fee.test.js':'original'}}
const after={id:1,files:{...before.files,'fee.js':'return total > 500'}}
const pass={tests:['fee'],failed:[],status:'pass'}
const fail={tests:['fee'],failed:['fee'],status:'fail'}
const baseline={point:before,result:pass,view:projectFeedback(before,pass)}
const broken=projectFeedback(after,fail,baseline)
assert.match(broken.message,/Passed at #0/)
assert.match(broken.hints[0],/fee\.js:1.*exactly at 500/)
assert.equal(broken.streak,1)
const repeated=projectFeedback(after,fail,{point:after,result:fail,view:broken})
assert.equal(repeated.streak,2)
for (const [point,result] of [
  [{...after,files:{...after.files,'fee.test.js':'different'}},fail],
  [after,{...fail,tests:['fee','new case']}]
]) {
  const changed=projectFeedback(point,result,baseline)
  assert.doesNotMatch(changed.message,/Passed at/)
  assert.match(changed.hints[0],/Tests changed/)
}
for (const bad of [{...pass,tests:[]},{...pass,failed:['fee']},{...fail,failed:['unknown']},{status:'incomplete'}])
  assert.equal(projectFeedback(after,bad,baseline).status,'incomplete')

const wrong={category:'wrong_sum',passed:false,input:'[3,3]',hints:['one','two'],trace:['line 1']}
const attempt={result:wrong,view:exerciseFeedback(wrong)}
assert.equal(exerciseFeedback(wrong,attempt).streak,2)
assert.equal(exerciseFeedback({...wrong,input:'[1,5]'},attempt).streak,1)
assert.deepEqual(exerciseFeedback({passed:true},attempt).trace,[])
const evidence={line:7,before:'second = 20',after:'second = 30',reason:'Both ranks now hold 30.'}
const ranked={...wrong,category:'returned_maximum',input:'[10,20,30]',evidence}
const priorRank={result:ranked,view:exerciseFeedback(ranked)}
assert.deepEqual(priorRank.view.evidence,evidence)
const advisory={category:'pattern_review',hints:['shrink?','move?'],trace:['assume two bounds'],
  evidence:{line:6,before:'a = 1',after:'a = 1',reason:'possible stall'}}
const logicPath=['Line 2 sets a','Line 6 checks a']
for(const item of [ranked,advisory]){
  const view=exerciseFeedback({...item,logicPath})
  assert.deepEqual(view.logicPath,logicPath)
  assert.deepEqual(view.trace,item.trace)
  assert.equal(exerciseFeedback({passed:true},{result:item,view}).logicPath,undefined)
}
const notice=exerciseFeedback(advisory,priorRank)
assert.equal(notice.status,'advisory')
assert.equal(notice.streak,0)
assert.deepEqual(notice.failed,[])
assert.deepEqual(notice.hints,advisory.hints)
assert.deepEqual(notice.trace,advisory.trace)
assert.deepEqual(notice.evidence,advisory.evidence)
assert.equal(exerciseFeedback({category:'unknown'},{result:advisory,view:notice}).evidence,undefined)
for (const next of [wrong,{passed:true},{category:'syntax'}])
  assert.equal(exerciseFeedback(next,priorRank).evidence,undefined)

async function checkContext() {
  const events=[{...before,segment:0},{...after,segment:0}]
  const recorder={session:{state:'recording',events},read:()=>events.at(-1).files}
  const runs=[]
  const review=new LiveReview(()=>({cancel(){this.isCancellationRequested=true}}),p=>runs.push(p.id))
  let outcome=fail
  review.start(recorder,{mode:'tests'},async()=>outcome)
  async function check() {
    review.sync()
    review.due=0
    review.tick(false)
    await review.running
    return review.view.message
  }
  const original=await check()
  assert.equal(original, projectFeedback(after,fail).message)
  // A successful hook arriving after the result can still label this edit.
  const edit=events.at(-1)
  edit.claude={tool:'Edit',lines:['Changed \u00b7 fee.js \u00b7 Outside scope']}
  assert.match(await check(),/^Claude edit \/ Outside scope\nFailing/)
  edit.manualLabel=true
  edit.origin='Human (manual)'
  assert.equal(await check(),original)
  edit.origin='AI (manual)'
  assert.match(await check(),/^AI edit \(manual label\)\nFailing/)
  edit.origin='Unknown'
  assert.equal(await check(),original)
  assert.deepEqual(runs,[1])

  outcome=pass
  const edited={...after.files,'fee.test.js':'new expectation'}
  events.push({id:2,segment:0,files:edited,claude:{tool:'Write'}})
  assert.match(await check(),/^Tests changed since #0\. Use Review changes.*original tests\.\nClaude edit\n1 test passed/)
  assert.equal(review.view.status,'passed')
  // The warning survives later source changes but the Claude label does not.
  events.push({id:3,segment:0,files:{...edited,'fee.js':'other'}})
  assert.match(await check(),/^Tests changed since #0\..*\n1 test passed/)
  events.push({id:4,segment:0,files:before.files})
  assert.equal(await check(),'1 test passed.')
  events.push({id:5,segment:1,files:edited})
  outcome=fail
  assert.equal(await check(),original)
  events.push({id:6,segment:1,files:before.files})
  assert.match(await check(),/^Tests changed since #5\..*\nFailing/)
  assert.deepEqual(runs,[1,2,3,4,5,6])
  review.stop()
}

async function checkRaces() {
  const recorder={session:{state:'recording',events:[before]},read:()=>before.files}
  const stored=[]
  const review=new LiveReview(()=>({cancel(){this.isCancellationRequested=true}}),p=>stored.push(p.id))
  let resolve
  const start=()=>review.start(recorder,{mode:'tests'},()=>new Promise(done=>{resolve=done}))
  start()
  review.due=0
  review.tick(true)
  assert.equal(review.view.status,'waiting')
  review.tick(false)
  assert.equal(review.view.status,'checking')
  // The file changed after execution began but before the next poll.
  recorder.read=()=>after.files
  resolve(pass)
  await review.running
  assert.equal(review.view.status,'waiting')
  assert.deepEqual(stored,[])
  recorder.session.events.push(after)
  review.sync()
  review.due=0
  review.tick(false)
  const old=review.running
  review.stop()
  start()
  resolve(fail)
  await old
  assert.equal(review.view.status,'waiting')
  assert.deepEqual(stored,[])
  review.due=0
  review.tick(false)
  resolve(pass)
  await review.running
  assert.deepEqual(stored,[1])
  recorder.session.events.push({...after,id:2})
  review.sync()
  assert.equal(review.view.status,'passed')
  assert.equal(review.view.point,2)
  recorder.session.state='paused'
  review.sync()
  assert.equal(review.view,null)
  console.log('Live feedback passed: boundaries, changed tests, late attribution, repeated attempts, stale results and restart.')
}
checkContext().then(checkRaces).catch(e=>{console.error(e);process.exitCode=1})
