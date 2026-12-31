'use strict'
const assert=require('node:assert/strict')
const {MistakeMemory}=require('./mistake-memory')

const memory=new MistakeMemory()
const check=(result,task='auto',name='practice.py')=>memory.observe(name,task,result)
const warning=(symbol,pattern,issue)=>({category:'pattern_review',symbol,pattern,issue})
const pair=warning('Solution.twoSum','pair_search','may reuse one index')
const graded={passed:false,category:'reused_index',detected:'two_sum',symbol:'twoSum'}
assert.equal(check(pair,'patterns'),undefined)
assert.equal(check(graded),undefined)
assert.equal(check({passed:false,category:'reused_index'},'two_sum','copy.py'),undefined)
const other={...pair,symbol:'match_costs',trace:['private'],input:'secret'}
const reminder=check(Object.freeze(other))
assert.match(reminder,/reusing one index/)
assert.doesNotMatch(reminder,/match_costs|private|secret|practice|twoSum/)
assert.equal(check(other),undefined)
assert.equal(check({...other,symbol:'Solution.match_costs'}),undefined)
assert.equal(check(graded),undefined)
assert.equal(new MistakeMemory().observe('practice.py','auto',other),undefined)

const lost=warning('locate','binary_search','may discard the target on ascending data')
const stalled=warning('firstTrue','binary_search','may stall')
assert.equal(check(lost),undefined)
assert.equal(check(stalled),undefined)
const search={category:'search_boundary',detected:'binary_search',passed:false}
assert.equal(check(search),undefined)
assert.equal(check({...search,category:'timeout'}),undefined)
const evidence={line:5,before:'lo = 0, hi = 2',after:'lo = 0, hi = 0'}
assert.match(check({...search,evidence}),/dropping the target/)
assert.match(check({...search,category:'timeout',evidence:{...evidence,after:evidence.before}}),/unchanged/)

const graph=warning('distance','bfs','may put the current node back')
assert.equal(check(graph),undefined)
assert.match(check({...graph,pattern:'dfs',symbol:'components'}),/current node/)
assert.equal(check({...graph,pattern:'dfs',symbol:'visit',issue:'may keep revisiting a cycle'}),undefined)
for (const result of [{category:'unknown'},{passed:true},{category:'syntax'},
  {...graph,symbol:undefined},{...graph,issue:'unknown issue',symbol:'newName'},
  {...graded,detected:'unrelated',symbol:'newName'}]) assert.equal(check(result),undefined)
console.log('Mistake memory passed: distinct functions, aliases, evidence, retry suppression and recording scope.')
