'use strict'
const assert=require('node:assert/strict')
const {AdaptiveHints}=require('./adaptive-hints')
const coach=new AdaptiveHints()
const hints=Object.freeze(['How does this step work?','Which half remains?'])
const warning=Object.freeze({category:'pattern_review',pattern:'binary_search',issue:'may discard',
  strategy:'binary search',symbol:'locate',hint:hints[0],hints,
  evidence:{line:5,before:'left = 0, right = 1',after:'left = 0, right = -1'},
  counterexample:{values:[1,2],index:1,target:2,inclusive:true}})
function check(id,result=warning,source='attempt '+id,name='student.py',task='auto',segment=1) {
  const next=coach.adapt({id,files:{[name]:source},segment},name,task,result)
  if (next.hints) {
    assert.equal(next.hint,next.hints[0])
    assert.equal(next.hints.length,2)
    assert.notEqual(next.hints[0],next.hints[1])
    assert.ok(next.hints.every(q=>q.endsWith('?')))
  }
  return next
}
assert.equal(check(0),warning)
assert.equal(check(1,warning,'attempt 0'),warning)
check(2,{category:'syntax'})
const retry=check(3)
assert.match(retry.hint,/\[1, 2\]/)
assert.match(retry.hints[1],/line 5/)
assert.deepEqual(check(3),retry)
assert.deepEqual(check(4,warning,'attempt 3'),retry)
const later=check(5,{...warning,evidence:{...warning.evidence,line:7}})
assert.match(later.hint,/line 7/)
assert.match(later.hints[1],/right = -1/)
assert.deepEqual(check(6).hints,check(7).hints)

for (const change of [
  ()=>check(1,{...warning,symbol:'other'}),
  ()=>check(1,{...warning,issue:'may stall'}),
  ()=>check(1,{category:'no_finding'}),
  ()=>check(1,{passed:true}),
  ()=>check(1,warning,'new','other.py'),
  ()=>check(1,warning,'new','student.py','patterns'),
  ()=>check(1,warning,'new','student.py','auto',2),
  ()=>coach.reset()
]) {
  coach.reset()
  check(0)
  change()
  assert.equal(check(2),warning)
}
const failure=Object.freeze({passed:false,category:'wrong_sum',input:'nums=[2, 7], target=9',
  symbol:'twoSum',detected:'two_sum',hints,hint:hints[0]})
assert.equal(check(3,failure),failure)
assert.match(check(4,failure).hint,/target=9/)
assert.match(check(5,failure).hints[1],/one step/)
assert.equal(check(6,{...failure,input:'other'}).hint,hints[0])
const ranked={...failure,evidence:{line:7,before:'second = 20',after:'second = 30'}}
check(7,ranked)
assert.match(check(8,ranked).hint,/second = 20/)
assert.match(check(9,ranked).hints[1],/second = 30/)
assert.deepEqual(JSON.stringify(coach),'{}')
console.log('Adaptive hints passed for graded and static retries, reruns and scope changes.')
