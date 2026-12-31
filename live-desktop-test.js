'use strict'
// Drive the same local protocol as the desktop. All code executed by these
// tests, including the marker files used to observe it, belongs to this fixture.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn} = require('node:child_process')
const {setTimeout: delay} = require('node:timers/promises')

async function test() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(),'ct live '))
  const root = path.join(tmp,'sample project')
  const marker = path.join(tmp,'executions.txt')
  const release = path.join(tmp,'release')
  const save = (name,body) => fs.writeFileSync(path.join(root,name),body)
  const executions = () => fs.existsSync(marker) ? fs.readFileSync(marker,'utf8').trim().split(/\r?\n/) : []
  fs.mkdirSync(root)
  const child = spawn(process.execPath,[path.join(__dirname,'desktop-backend.js')],{
    windowsHide:true,cwd:__dirname,stdio:['pipe','pipe','inherit'],
    env:{...process.env,CODETWIN_DESKTOP_DATA:path.join(tmp,'history')}
  })
  const closed = new Promise(resolve=>child.once('close',resolve))
  const lines = readline.createInterface({input:child.stdout,crlfDelay:Infinity})
  const replies = lines[Symbol.asyncIterator]()
  let id = 0
  async function send(op,fields={},refuse=false) {
    const timer = setTimeout(()=>child.kill(),30000)
    try {
      child.stdin.write(JSON.stringify({op,id:++id,...fields})+'\n')
      const {done,value} = await replies.next()
      assert.ok(!done,'Desktop stopped during '+op)
      const reply = JSON.parse(value)
      assert.equal(reply.id,id)
      assert.equal(reply.ok,!refuse,op+' '+(reply.error||'unexpected success'))
      if (refuse) assert.ok(reply.error)
      return reply.data
    } finally { clearTimeout(timer) }
  }
  async function wait(description,ready) {
    const deadline = Date.now()+25000
    let state
    do {
      state = await send('state')
      assert.equal(state.state,'recording',state.error)
      if (ready(state)) return state
      await delay(100)
    } while (Date.now() < deadline)
    assert.fail(description+' timed out: '+JSON.stringify(state))
  }
  const result = (status,point) => wait(status+' at #'+point,
    s=>s.live?.status===status && s.live.point===point && s.events.at(-1).id===point)
  const exercise = {approved:true,mode:'exercise',task:'second_largest',name:'student.py'}
  const tests = {approved:true,mode:'tests'}
  try {
    const wrong = [
      'from pathlib import Path',
      'Path('+JSON.stringify(marker)+').write_text("exercise\\n", encoding="utf8")',
      'def second_largest(nums):',
      '    return max(nums)'
    ].join('\n')
    const right = 'def second_largest(nums):\n    values = sorted(set(nums))\n    return values[-2] if len(values)>1 else None\n'
    save('student.py',wrong)
    const student = await send('start',{root,names:['student.py']})
    assert.equal(student.live,null)
    for (const invalid of [
      {...exercise,approved:false}, {...exercise,mode:'unknown'},
      {...exercise,name:'../student.py'}, {...exercise,name:'untracked.py'},
      {...exercise,task:'unknown'}
    ]) await send('liveStart',invalid,true)
    await delay(1400)
    assert.equal((await send('state')).live,null)
    assert.deepEqual(executions(),[],'Recording or rejected consent executed code')

    await send('liveStart',exercise)
    const failure = await result('failed',0)
    assert.deepEqual(executions(),['exercise'])
    assert.equal(failure.live.mode,'exercise')
    assert.ok(failure.live.hints.length && failure.live.trace.length)
    assert.ok(failure.live.message.includes('20') && failure.live.message.includes('30'))
    save('student.py','def second_largest(nums):\n')
    const incomplete = await result('incomplete',1)
    assert.deepEqual(incomplete.live.trace,[],'Incomplete code must not show the old trace')
    save('student.py',right)
    const fixed = await result('passed',2)
    assert.deepEqual(fixed.live.hints,[])
    assert.equal(fixed.live.trajectory.kind,'recovered')
    const comparison = {point:2,before:0,after:2}
    const compared = await send('exerciseDiff',comparison)
    assert.match(compared.diff,/return max/)
    assert.match(compared.diff,/sorted/)
    await send('exerciseDiff',{...comparison,before:1},true)
    await send('exerciseDiff',{...comparison,point:1},true)
    assert.deepEqual(fixed.runs,[],'Exercise feedback must not count as a project test')
    assert.equal((await send('liveStop')).live,null)
    await send('exerciseDiff',comparison,true)
    fs.unlinkSync(marker)
    save('student.py',wrong)
    await wait('save after liveStop',s=>s.events.length===4)
    await delay(1400)
    assert.deepEqual(executions(),[])
    await send('stop')
    assert.equal((await send('open',{root,start:student.start})).live,null)
    await send('liveStart',exercise,true)

    // The equivalent one-shot check can finish before the live debounce.
    // Its result must satisfy the queued request without running twice.
    const counted = wrong.replace('.write_text("exercise\\n", encoding="utf8")',
      '.open("a", encoding="utf8").write("exercise\\n")')
    save('student.py',counted)
    await send('start',{root,names:['student.py']})
    await send('liveStart',exercise)
    const once = await send('exercise',exercise)
    assert.equal(once.passed,false)
    assert.equal((await send('state')).live.status,'failed')
    await delay(1800)
    assert.deepEqual(executions(),['exercise'])
    await send('exercise',exercise)
    const watched = (await send('state')).live
    assert.equal(watched.streak,1,'A rerun is not another edit')
    await send('exercise',{...exercise,task:'two_sum'})
    assert.deepEqual((await send('state')).live,watched,'Other tasks must not replace the watched result')
    await send('stop')
    fs.unlinkSync(marker)

    // A student can replace the problem in the same editor tab. Detect it
    // from each saved copy without carrying over the prior attempt streak.
    const binary = 'def binary_search(nums, target):\n    return -1\n'
    const pair = 'class Solution:\n    def twoSum(self, nums, target):\n        return [0, 0]\n'
    save('student.py',binary)
    await send('start',{root,names:['student.py']})
    await send('liveStart',{...exercise,task:'auto'})
    let point = 0
    async function autoResult(status,body) {
      if (body !== undefined) save('student.py',body)
      const {live,runs} = await result(status,point++)
      assert.equal(live.task,'auto')
      assert.deepEqual(runs,[],'Automatic exercises must not be recorded as project tests')
      return live
    }
    const search = await autoResult('failed')
    assert.equal(search.detected,'binary_search')
    assert.equal(search.symbol,'binary_search')
    assert.equal(search.streak,1)
    const retry = await autoResult('failed',binary.replace('return -1','return -1 + 0'))
    assert.equal(retry.streak,2)
    const switched = await autoResult('failed',pair)
    assert.equal(switched.detected,'two_sum')
    assert.equal(switched.symbol,'Solution.twoSum')
    assert.equal(switched.streak,1)
    assert.ok(switched.trace.length)

    // Ambiguous or unfinished code must be rejected before module execution.
    const sentinel = 'from pathlib import Path\nPath('+JSON.stringify(marker)+').write_text("unexpected")\n'
    for (const body of [
      binary + right,
      'def unknown(nums):\n    return len(nums)\n',
      'def binary_search(nums, target):\n',
      'def binary_search(nums):\n    return -1\n'
    ]) {
      const skipped = await autoResult('incomplete',sentinel + body)
      assert.deepEqual(executions(),[],'Executed an unrecognized exercise: '+body)
      assert.deepEqual(skipped.trace,[])
      assert.deepEqual(skipped.hints,[])
      assert.equal(skipped.streak,0)
    }
    const draft = sentinel+'def binarySearch(a,t):\n lo,hi=0,len(a)-1\n while lo<=hi:\n'+
      '  mid=(lo+hi)//2\n  if a[mid]<t: hi=mid-1\n'
    const warning = await autoResult('advisory',draft)
    assert.equal(warning.strategy,'binary search')
    assert.deepEqual(warning.counterexample.values,[1,2])
    assert.equal(warning.counterexample.target,2)
    const another = await autoResult('advisory',draft.replace('hi=mid-1','hi=mid'))
    assert.notEqual(another.hints[0],warning.hints[0])
    assert.match(another.hints[0],/ascending \[1, 2\]/)
    assert.equal((await send('exercise',{...exercise,task:'auto'})).hint,another.hints[0])
    const cleared = await autoResult('ungraded',draft.replace('hi=mid-1','lo=mid+1'))
    assert.equal(cleared.trajectory.kind,'cleared')
    const similar = await autoResult('advisory',draft.replace('binarySearch','locate'))
    assert.match(similar.message,/Earlier in this recording/)
    assert.deepEqual(executions(),[],'No unfinished search should run')
    const recognized = await autoResult('passed',right)
    assert.equal(recognized.detected,'second_largest')
    assert.equal(recognized.streak,0)
    await send('liveStop')
    const patterns = {...exercise,task:'patterns'}
    await send('liveStart',patterns)
    await result('ungraded',point-1)
    const stack = sentinel+'def dailyTemperatures(values):\n pending=[]\n for v in values:\n'+
      '  while pending[-1]<v and pending: pending.pop()\n  pending.append(v)\n'
    save('student.py',stack)
    const alert = await result('advisory',point++)
    assert.equal(alert.live.pattern,'stack')
    assert.equal(alert.live.streak,0)
    assert.equal(alert.live.hints.length,2)
    assert.equal(alert.live.evidence.line,6)
    assert.equal((await send('exercise',patterns)).pattern,'stack')
    save('student.py',stack.replace('pending[-1]<v and pending','pending and pending[-1]<v'))
    const clean = await result('ungraded',point)
    assert.deepEqual(clean.live.trace,[])
    assert.deepEqual(clean.live.hints,[])
    assert.equal(clean.live.evidence,undefined)
    assert.equal(clean.live.trajectory.kind,'cleared')
    assert.match(clean.live.trajectory.summary,/No tests ran/)
    assert.doesNotMatch(clean.live.trajectory.summary,/pass|fail/i)
    const prices = sentinel+'def twoSum(prices,budget):\n seen={}\n for i,x in enumerate(prices):\n'+
      '  seen[x]=i\n  if budget-x in seen: return i,seen[budget-x]\n'
    save('student.py',prices)
    const reuse = await result('advisory',++point)
    assert.equal(reuse.live.pattern,'pair_search')
    assert.equal(reuse.live.evidence.line,6)
    assert.equal(reuse.live.streak,0)
    save('student.py',prices.replace('  seen[x]=i\n','')+'  seen[x]=i\n')
    const distinct = await result('ungraded',++point)
    assert.deepEqual(distinct.live.trace,[])
    assert.equal(distinct.live.evidence,undefined)
    const recursive = sentinel+'def paths(n):\n if n<=1: return n\n return paths(n)+paths(n-1)\n'
    save('student.py',recursive)
    const repeat = await result('advisory',++point)
    assert.equal(repeat.live.pattern,'recursion')
    assert.equal(repeat.live.evidence.line,5)
    const shared = sentinel+'def grid(m,n):\n ways=[[0]*n]*m\n ways[0][0]=1\n return ways\n'
    save('student.py',shared)
    const rows = await result('advisory',++point)
    assert.equal(rows.live.pattern,'dynamic_programming')
    assert.equal(rows.live.evidence.after,'ways[0][0] = 1, ways[1][0] = 1')
    assert.equal(rows.live.streak,0)
    save('student.py',shared.replace('[[0]*n]*m','[[0]*n for _ in range(m)]'))
    const independent = await result('ungraded',++point)
    assert.equal(independent.live.evidence,undefined)
    assert.deepEqual(independent.live.hints,[])
    const walk = sentinel+'def visit(g,u,seen):\n if u in seen: return\n for v in g[u]:\n  visit(g,v,seen)\n seen.add(u)\n'
    save('student.py',walk)
    const delayed = await result('advisory',++point)
    assert.equal(delayed.live.pattern,'dfs')
    assert.equal(delayed.live.evidence.line,6)
    assert.equal(delayed.live.streak,0)
    save('student.py',walk.replace(' seen.add(u)\n','').replace(' for v',' seen.add(u)\n for v'))
    const visited = await result('ungraded',++point)
    assert.equal(visited.live.evidence,undefined)
    assert.deepEqual(visited.live.trace,[])
    const reverseList = sentinel+'def flip(head):\n prev,curr=None,head\n while curr:\n'+
      '  curr.next=prev\n  prev=curr\n  curr=curr.next\n return prev\n'
    save('student.py',reverseList)
    const lostLink = await result('advisory',++point)
    assert.equal(lostLink.live.pattern,'linked_list')
    assert.equal(lostLink.live.evidence.line,8)
    assert.equal(lostLink.live.streak,0)
    const depth = sentinel+'def depth(node):\n if not node: return 0\n'+
      ' return 1+max(depth(node.left),depth(node.left))\n'
    save('student.py',depth)
    const repeatedChild = await result('advisory',++point)
    assert.equal(repeatedChild.live.pattern,'binary_tree')
    assert.equal(repeatedChild.live.evidence.line,5)
    save('student.py',depth.replace('node.left))','node.right))'))
    const bothChildren = await result('ungraded',++point)
    assert.equal(bothChildren.live.evidence,undefined)
    assert.deepEqual(bothChildren.live.trace,[])
    assert.deepEqual(executions(),[],'Patterns only must never execute recognized submissions')
    assert.deepEqual((await send('stop')).runs,[])

    // Use the shipped checkout example. Two unfinished features already fail
    // on the baseline, but the delivery boundary specifically used to pass.
    const demo = ['checkout.py','pricing.py','test_checkout.py']
    for (const name of demo) save(name,fs.readFileSync(path.join(__dirname,'demo',name)))
    await send('start',{root,names:demo})
    await send('liveStart',tests)
    const baseline = await result('failed',0)
    assert.ok(!baseline.live.failed.some(name=>name.includes('test_boundary')))
    const source = fs.readFileSync(path.join(root,'pricing.py'),'utf8')
    save('pricing.py',source.replace('>= 500','> 500'))
    const regression = await result('failed',1)
    assert.match(regression.live.message,/Passed at #0.*test_boundary/)
    assert.match(regression.live.hints[0],/pricing\.py:6.*exactly at 500/)
    assert.equal(regression.live.streak,1)
    save('pricing.py',source)
    await send('checkpoint')
    await send('test',{approved:true})
    await delay(1500)
    const retested = await result('failed',2)
    assert.deepEqual(retested.live.failed,baseline.live.failed)
    assert.deepEqual(retested.runs.map(r=>r.checkpoint),[0,1,2])
    await send('stop')

    // This suite deliberately stalls on one version, making it possible to
    // save a replacement while that exact version is still running.
    const js = value => save('fee.js','module.exports = '+JSON.stringify(value)+'\n')
    js('broken')
    save('fee.test.js',[
      "const fs = require('node:fs')",
      "const test = require('node:test')",
      "const assert = require('node:assert/strict')",
      "const fee = require('./fee.js')",
      "test('boundary', async () => {",
      "  fs.appendFileSync("+JSON.stringify(marker)+",fee+'\\n')",
      "  if (fee==='slow') {",
      "    const end = Date.now()+15000",
      "    while (!fs.existsSync("+JSON.stringify(release)+") && Date.now()<end)",
      "      await new Promise(resolve=>setTimeout(resolve,50))",
      "  }",
      "  assert.equal(fee,'fixed')",
      "})"
    ].join('\n'))
    const initial = await send('start',{root,names:['fee.js','fee.test.js']})
    assert.equal(initial.live,null)
    await send('liveStart',{mode:'tests'},true)
    await send('liveStart',tests)
    const broken = await result('failed',0)
    assert.ok(broken.live.failed.some(name=>name.includes('boundary')))
    assert.deepEqual(broken.runs.map(r=>r.status),['fail'])
    js('intermediate')
    // Two rapid edits must not run checks on the transient value.
    js('slow')
    await wait('in-flight test',s=>s.live?.status==='checking' && executions().includes('slow'))
    js('fixed')
    await wait('superseding save',s=>s.events.length===3)
    fs.writeFileSync(release,'')
    const passing = await result('passed',2)
    assert.deepEqual(passing.live.failed,[])
    assert.deepEqual(executions(),['broken','slow','fixed'])
    assert.deepEqual(passing.runs.map(r=>[r.checkpoint,r.status]),[[0,'fail'],[2,'pass']])

    const paused = await send('pause')
    assert.equal(paused.live,null)
    await send('liveStart',tests,true)
    js('private')
    assert.equal((await send('resume')).live,null)
    js('after-resume')
    await wait('post-resume save',s=>s.events.length===5)
    await delay(1400)
    assert.deepEqual(executions(),['broken','slow','fixed'],'Resume reused expired consent')
    await send('liveStart',tests)
    const stopped = await send('stop')
    assert.equal(stopped.live,null)
    await delay(1400)
    assert.deepEqual(executions(),['broken','slow','fixed'],'Stop did not cancel the queued check')
    const reopened = await send('open',{root,start:initial.start})
    assert.equal(reopened.live,null)
    assert.deepEqual(reopened.runs,passing.runs)
    console.log('Live review passed: opt-in, exercise feedback, project checks, stale results, pause, stop and history.')
  } finally {
    fs.writeFileSync(release,'')
    child.stdin.end()
    const timer = setTimeout(()=>child.kill(),5000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
    fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3})
  }
}

test().catch(error=>{ console.error(error); process.exitCode=1 })
