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
  // The same four families should reach real live feedback without loading
  // the unfinished module, including a switch between graph traversals.
  const sentinel='raise AssertionError("unfinished code ran")\n'
  const window=sentinel+'def lengthOfLongestSubstring(s):\n left=0\n seen=set()\n for x in s:\n'+
    '  while x in seen:\n   left+=1\n   seen.remove(s[left])\n  seen.add(x)'
  const series=sentinel+'def ways(n):\n t=[0]*(n+1)\n t[0],t[1]=0,1\n'+
    ' for i in range(1,n+1):\n  t[i]=t[i-1]+t[i-2]'
  const recursion=sentinel+'def count(n):\n prev=count(n-1)\n if n<=1: return 1'
  const graph=sentinel+'def walk(g,start):\n seen={start}\n q=[start]\n while q:\n'+
    '  u=q.pop(0)\n  for v in g[u]:\n   if u not in seen:\n    seen.add(v)\n    q.append(v)'
  for (const [source,strategy,fix] of [
    [window,'sliding window',window.replace('left+=1\n   seen.remove(s[left])','seen.remove(s[left])\n   left+=1')],
    [series,'dynamic programming',series.replace('range(1','range(2')],
    [recursion,'recursion',sentinel+'def count(n):\n if n<=1: return 1\n prev=count(n-1)'],
    [graph,'breadth-first search',graph.replace('if u not','if v not')]
  ]) {
    const notice=await save(source)
    assert.equal(notice.status,'advisory')
    assert.equal(notice.strategy,strategy)
    assert.equal(notice.hints.length,2)
    const retry=await save(source.replace('):\n','):\n\n'))
    assert.notEqual(retry.hints[0],notice.hints[0])
    const corrected=await save(fix)
    assert.equal(corrected.status,'ungraded')
    assert.equal(corrected.trajectory.kind,'cleared')
    assert.deepEqual(corrected.trace,[])
  }
  const stack=graph.replace('pop(0)','pop()').replace('if u not','if v not')
  assert.match((await save(stack)).trajectory.summary,/breadth-first search to depth-first search/)
  const again=await save(stack.replace('walk','traverse').replace('if v not','if u not'))
  assert.match(again.message,/Earlier in this recording/)
  // Student-style submissions. If a static review ever loads the code,
  // the sentinel raises before any Solution method can be called.
  const subsets='def subsets(self, nums: List[int]):\n out=[]\n path=[]\n def dfs(start):\n'+
    '  out.append(path)\n  for i in range(start,len(nums)):\n   path.append(nums[i])\n'+
    '   dfs(i+1)\n   path.pop()\n dfs(0)'
  const heap='def findKthLargest(self,nums,k):\n h=[]\n for x in nums:\n  heapq.heappush(h,x)\n  if len(h)>k: h.pop()'
  const jump='def canJump(self,nums):\n reach=0\n for i,x in enumerate(nums):\n  if i>reach: return False\n  reach=i+x'
  const prefix='def subarraySum(self,nums,k):\n seen={0:1}\n total=0\n count=0\n for x in nums:\n  total+=x\n'
  const write='  seen[total]=seen.get(total,0)+1'
  const read='  count+=seen.get(total-k,0)'
  const seeded=prefix+read+'\n'+write
  const queue='def maxSlidingWindow(self,nums,k):\n q=deque()\n out=[]\n for i,x in enumerate(nums):\n'+
    '  if q and q[0]<i-k: q.popleft()\n  while q and nums[q[-1]]<=x: q.pop()\n'+
    '  q.append(i)\n  if i>=k-1: out.append(nums[q[0]])'
  const wrap=src=>sentinel+'class Solution:\n'+src.split('\n').map(line=>' '+line).join('\n')
  for (const [draft,fix,ret,strategy,line] of [
    [subsets,subsets.replace('out.append(path)','out.append(path.copy())'),'out','backtracking','out.append(path)'],
    [heap,heap.replace('h.pop()','heapq.heappop(h)'),'h[0]','heap','h.pop()'],
    [jump,jump.replace('reach=i+x','reach=max(reach,i+x)'),'True','greedy','reach=i+x'],
    [prefix+write+'\n'+read,seeded,'count','prefix sums',write],
    [seeded.replace('{0:1}','{}'),seeded,'count','prefix sums',read],
    [queue,queue.replace('q[0]<i-k','q[0]<=i-k'),'out','monotonic queue','q[0]<i-k']
  ]) {
    const source=wrap(draft)
    const notice=await save(source)
    assert.equal(notice.status,'advisory',strategy)
    assert.equal(notice.strategy,strategy)
    assert.ok(source.split('\n')[notice.evidence.line-1].includes(line))
    assert.ok(notice.trace.length>=3)
    assert.equal(new Set(notice.hints).size,2)
    assert.ok(notice.hints.every(q=>q.endsWith('?')&&!notice.message.includes(q)))
    const revised=await save(source.replaceAll('nums','values'))
    assert.notEqual(revised.hints[0],notice.hints[0])
    const cleared=await save(wrap(fix))
    assert.equal(cleared.status,'ungraded')
    assert.equal(cleared.strategy,strategy)
    assert.equal(cleared.trajectory.kind,'cleared')
    assert.deepEqual(cleared.hints,[])
    assert.equal(cleared.evidence,undefined)
    const completed=await raw(source+'\n  return '+ret,'patterns')
    assert.equal(completed.category,'pattern_review')
    assert.equal(completed.passed,undefined)
    const corrected=await raw(wrap(fix)+'\n  return '+ret,'patterns')
    assert.equal(corrected.category,'no_finding')
    const repeated=await save(source.replace('def ','def other_'))
    assert.match(repeated.message,/Earlier in this recording/)
    assert.equal(repeated.trajectory,undefined)
  }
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
