'use strict'
const assert=require('node:assert/strict')
const {ExerciseHistory}=require('./exercise-history')
const history=new ExerciseHistory()
const pass={passed:true,detected:'two_sum',symbol:'twoSum',approach:'Nested loops detected'}
const fail={...pass,passed:false,input:'private input',trace:['private trace'],hint:'private hint'}
const syntax={category:'syntax'}
const warning={category:'pattern_review',symbol:'locate',pattern:'binary_search',issue:'stall'}
const clean={category:'unknown',symbol:'locate'}
function observe(id,result,source='edit '+id,name='solution.py',task='auto',segment=0) {
  return history.observe({id,segment,files:{[name]:source}},name,task,result)
}

// Keep the first failure even when a later attempt fails on another case.
assert.equal(observe(0,pass,'first\nold\nlast'),undefined)
const first=observe(1,fail,'first\nnew\nlast')
assert.deepEqual(first,{kind:'regression',before:0,after:1,
  summary:'Last pass #0. First failed check #1. Line 2 changed.'})
assert.deepEqual(observe(1,fail,'first\nnew\nlast'),first)
assert.deepEqual(observe(2,{...fail,input:'different'}),first)
assert.equal(observe(3,syntax),undefined)
assert.deepEqual(observe(4,pass),{kind:'recovered',before:2,after:4,
  summary:'Passing again at #4. Last failed check #2. Line 1 changed.'})
assert.equal(observe(5,pass),undefined)
const strategy=observe(6,{...pass,approach:'Dictionary detected'},'two\nlines')
assert.equal(strategy.kind,'approach')
assert.match(strategy.summary,/Both #5 and #6 passed.*nested loops to dictionary/)
assert.doesNotMatch(strategy.summary,/Line /)

history.reset()
assert.equal(observe(0,fail),undefined)
assert.equal(observe(1,syntax),undefined)
assert.match(observe(2,pass).summary,/^Passed at #2. Last failed check #0/)
assert.equal(observe(3,fail,'edit 2'),undefined)
assert.equal(observe(4,fail),undefined)

for (const change of [
  ()=>observe(1,{...fail,symbol:'Solution.twoSum'}),
  ()=>observe(1,{...fail,detected:'another'}),
  ()=>observe(1,fail,'changed','other.py'),
  ()=>observe(1,fail,'changed','solution.py','two_sum'),
  ()=>observe(1,fail,'changed','solution.py','auto',1),
  ()=>observe(1,syntax,'bad','other.py'),
  ()=>observe(1,{category:'unknown'}),
  ()=>observe(1,{...fail,symbol:undefined}),
  ()=>history.reset()
]) {
  history.reset()
  observe(0,pass)
  assert.equal(change(),undefined)
  assert.equal(observe(2,fail),undefined)
}

history.reset()
assert.equal(observe(0,clean),undefined)
const flagged=observe(1,warning)
assert.equal(flagged.kind,'warning')
assert.deepEqual(observe(2,warning),flagged)
const cleared=observe(3,clean)
assert.equal(cleared.kind,'cleared')
assert.match(cleared.summary,/No tests ran/)
assert.doesNotMatch(cleared.summary,/pass|fail/i)
assert.equal(observe(4,{...pass,symbol:'locate'}),undefined)
console.log('Exercise history passed: first failure, recovery, approach, scope and ungraded warnings.')
