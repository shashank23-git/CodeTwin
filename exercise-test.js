const {run}=require('./worker')
const assert=require('node:assert/strict')
const fs=require('node:fs')
async function test(){
 const check=(text,name='second_largest')=>run({'student.py':text},process.argv[2]||'python',undefined,name)
 const r=await check(fs.readFileSync('exercises/student.py','utf8'))
 assert.ok(r.message.includes('expected 20, got 30')&&r.hint&&r.trace.length)
 function failure(result,category){
   assert.equal(result.passed,false)
   assert.equal(result.category,category)
   for(const key of ['task','approach','input','expected','actual'])assert.equal(typeof result[key],'string')
   assert.equal(result.hint,result.hints[0])
   assert.equal(result.hints.length,2)
   assert.ok(result.hints.every(question=>question.endsWith('?')))
   assert.notEqual(result.hints[0],result.hints[1])
   assert.ok(result.trace.length<=32)
 }
 failure(r,'returned_maximum')
 assert.equal(r.input,'nums=[10, 20, 30]')
 assert.equal(r.expected,'20')
 assert.equal(r.actual,'30')
 const good=await check('def second_largest(a):\n v=sorted(set(a))\n return v[-2] if len(v)>1 else None')
 assert.ok(good.passed && !good.hints && good.checks===9)
 const loops=await check('def two_sum(a,t):\n for i,x in enumerate(a):\n  for j,y in enumerate(a):\n   if i!=j and x+y==t:return j,i','two_sum')
 assert.ok(loops.passed && loops.approach==='Nested loops detected')
 const dictionary=await check('def two_sum(a,t):\n d={}\n for i,x in enumerate(a):\n  if t-x in d:return d[t-x],i\n  d[x]=i','two_sum')
 assert.ok(dictionary.passed && dictionary.approach==='Dictionary detected' && dictionary.checks===9)
 for(const [text,category] of [
   ['def second_largest(a','syntax'],
   ['def not_ready(a):pass','definition'],
   ['raise ValueError()\ndef second_largest(a):pass','load_error']
 ]){
   const incomplete=await check(text)
   assert.equal(incomplete.category,category)
   assert.ok(!Object.hasOwn(incomplete,'passed') && !incomplete.hints)
 }
 failure(await check('def second_largest(a):return sorted(a)[-2]'),'repeated_maximum')
 failure(await check('def second_largest(a):return max(0,sorted(set(a))[-2])'),'all_negative')
 failure(await check('def second_largest(a):return sorted(set(a))[-2]'),'too_few_distinct')
 failure(await check('def second_largest(a):return a[10]'),'runtime_error')
 failure(await check('def two_sum(a,t):return 0,0','two_sum'),'reused_index')
 failure(await check('def two_sum(a,t):return a[:2]','two_sum'),'values_instead_of_indices')
 failure(await check('def two_sum(a,t):return (0,1) if a[0]!=a[1] else None','two_sum'),'duplicate_pair')
 failure(await check('def two_sum(a,t):return 0,2','two_sum'),'wrong_sum')
 failure(await check('def two_sum(a,t):return -1,10','two_sum'),'index_out_of_bounds')
 const partial=await check('def two_sum(a,t):\n for i,x in enumerate(a):\n  for j in range(i+1,len(a)):\n   if (i==0 or j==i+1) and x+a[j]==t: return i,j','two_sum')
 failure(partial,'pair_format')
 assert.equal(partial.input,'nums=[8, 3, 11, 4, 1], target=7')
 console.log('Exercise checks passed: two strategies, progressive hints, counterexamples, traces and incomplete saves.')
}
test().catch(e=>{console.error(e);process.exitCode=1})
