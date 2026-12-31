'use strict'
const assert=require('node:assert/strict')
const {LiveReview}=require('./live-review')
const {run}=require('./worker')
const {ExerciseHistory}=require('./exercise-history')
const name='student.py'
const raw=(source,task='auto')=>run({[name]:source},process.argv[2]||'python',undefined,task)
const binary='raise RuntimeError("draft executed")\ndef binarySearch(a,t):\n'+
  ' lo,hi=0,len(a)-1\n while lo<=hi:\n  mid=(lo+hi)//2\n  if a[mid]<t: hi=mid-1\n'
const nested='def twoSum(a,t):\n for i in range(len(a)):\n  for j in range(i+1,len(a)):\n   if a[i]+a[j]==t: pass'
const lookup='def twoSum(a,t):\n seen={}\n for i,x in enumerate(a):\n  if t-x in seen: pass'

async function check() {
  const events=[]
  const recorder={session:{state:'recording',events},read:()=>events.at(-1).files}
  const live=new LiveReview(()=>({cancel(){}}),()=>assert.fail('Exercise data must stay out of test history'))
  async function save(source) {
    events.push({segment:0,id:events.length,files:{[name]:source}})
    if(events.length===1)live.start(recorder,{mode:'exercise',name,task:'auto'},files=>raw(files[name]))
    live.sync()
    live.due=0
    live.tick(false)
    await live.running
    return live.view
  }
  const initial=await save(binary)
  assert.equal(initial.status,'advisory')
  assert.equal(initial.evidence.line,6)
  assert.deepEqual(initial.counterexample.values,[1,2])
  assert.equal(initial.counterexample.target,2)
  assert.equal(initial.strategy,'binary search')
  assert.doesNotMatch(initial.message,/Earlier in this recording/)
  const attempt=binary.replace('hi=mid-1','hi=mid')
  const retry=await save(attempt)
  assert.notEqual(retry.hints[0],initial.hints[0])
  assert.match(retry.hints[0],/ascending \[1, 2\]/)
  const manual=live.accept(events.at(-1),await raw(attempt),true,{task:'auto',name})
  assert.equal(manual.hint,retry.hints[0])
  assert.equal((await save(binary.replace('hi=mid-1','lo=mid+1'))).trajectory.kind,'cleared')
  const different=await save(binary.replace('binarySearch','locate'))
  assert.match(different.message,/Earlier in this recording/)
  assert.equal(different.trajectory,undefined)
  assert.equal((await save(nested)).status,'ungraded')
  const switched=await save(lookup)
  assert.equal(switched.status,'ungraded')
  assert.equal(switched.trajectory.kind,'approach')
  assert.match(switched.trajectory.summary,/nested loops to dictionary lookup/)
  assert.doesNotMatch(switched.trajectory.summary,/passed|failed/i)
  live.stop()
  assert.doesNotMatch(JSON.stringify(recorder.session),/counterexample|trajectory|Earlier in this recording/)

  for (const mode of ['auto','patterns']) {
    const partlyTyped=await raw(binary+'  else:\n',mode)
    assert.equal(partlyTyped.category,'pattern_review')
    assert.equal(partlyTyped.passed,undefined)
    assert.equal(partlyTyped.evidence.line,6)
    assert.equal((await raw(binary+'  else:\n   x = (',mode)).category,'syntax')
  }
  const normal=await raw('def binarySearch(a,t):\n lo,hi=0,len(a)-1\n while lo<=hi:\n  mid=(lo+hi)//2\n'+
    '  if a[mid]==t: return mid\n  if a[mid]<t: lo=mid+1\n  else: hi=mid-1\n return -1')
  assert.equal(normal.passed,true)
  const inPlace=await raw('def moveZeroes(a):\n for _ in a:\n  for j in range(len(a)-1):\n'+
    '   if a[j]==0: a[j],a[j+1]=a[j+1],a[j]')
  assert.equal(inPlace.passed,true)
  const clean=new ExerciseHistory().review({segment:0,id:0,files:{[name]:binary}},name,'auto',await raw(binary))
  assert.doesNotMatch(clean.message,/Earlier in this recording/)
  console.log('Draft review, guidance, memory, approach changes and completed exercises passed.')
}
check().catch(err=>{console.error(err);process.exitCode=1})
