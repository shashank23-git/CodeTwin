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
  console.log('Live feedback passed: boundaries, changed tests, repeated attempts, stale results and restart.')
}
checkRaces().catch(e=>{console.error(e);process.exitCode=1})
