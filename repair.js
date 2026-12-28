'use strict'
const engine = require('./engine')
const {complete,testFile} = require('./impact')

function sameIds(a,b) {
  return a.length===b.length && a.every(id=>b.includes(id))
}

function passes(run,tests) {
  return complete(run) && run.status==='pass' && sameIds(run.tests,tests)
}

// Keep the recorded test edits intact. A separate history with the earlier
// tests held fixed lets the ordinary replay engine isolate a source change.
async function previewRepair(events,execute,token,python,strategy,checkFresh=()=>{}) {
  const base=events[0], last=events.at(-1)
  if (events.length<2 || events.some((e,i)=>e.id!==base.id+i || e.segment!==base.segment))
    throw Error('Choose checkpoints from the same recording segment.')
  const names=Object.keys(base.files)
  const tests=names.filter(testFile)
  if (!tests.some(n=>base.files[n]!==last.files[n]))
    throw Error('The test files match. Use Preview recovery instead.')
  function withTests(files,from) {
    const copy={...files}
    for (const n of tests) copy[n]=from[n]
    if (Object.values(copy).reduce((total,s)=>total+Buffer.byteLength(s),0)>256*1024)
      throw Error('A replay copy exceeds 256 KiB. Choose a smaller recording.')
    return copy
  }
  const replay=events.map(e=>{
    if (Object.keys(e.files).length!==names.length || names.some(n=>typeof e.files[n]!=='string'))
      throw Error('Tracked files changed during this recording.')
    return {...e,files:withTests(e.files,base.files)}
  })
  function guard() {
    if (token.isCancellationRequested) throw Error('Cancelled')
    checkFresh()
  }
  async function run(files) {
    guard()
    const result=await execute(files,token)
    guard()
    if (!complete(result)) throw Error('Test run incomplete. '+(result?.message||'Check the test setup.'))
    return result
  }
  const result=await engine.search(replay,run,()=>token.isCancellationRequested,python,strategy)
  guard()
  const log=['Replayed source edits using tests from #'+base.id+'.',...result.log]
  const blocked={verified:false,tests:[],originalTests:[],conflicts:[],log}
  if (!result.files) return {...blocked,reason:result.reason}

  const files=withTests(result.files,last.files)
  const edits=names.filter(n=>files[n]!==last.files[n])
  if (edits.length!==1 || testFile(edits[0])) throw Error('Expected a single source repair.')
  const candidate={...blocked,files,originalTests:result.tests}
  // Establish the test identities independently for each version. The
  // current suite may have added coverage since the original regression.
  const current=await run(last.files)
  const first=await run(files)
  const second=await run(files)
  if (!sameIds(first.tests,current.tests) || !sameIds(second.tests,current.tests) ||
      !sameIds(first.failed,second.failed)) {
    log.push('The latest tests changed identity or gave inconsistent results. Apply is disabled.')
    return {...candidate,reason:'Latest test results were inconsistent'}
  }
  if (first.failed.length) {
    log.push('The repair passed the original tests twice. The listed latest tests failed on both runs.')
    return {...candidate,conflicts:first.failed,reason:'The repair conflicts with the latest tests'}
  }
  log.push('The latest tests also passed twice. Only '+edits[0]+' would change.')
  return {...candidate,verified:true,tests:current.tests,originalFiles:result.files,
    reason:'Repair passed both test suites twice'}
}

// Called inside prepare(...).apply so either failure triggers rollback.
async function verifyRepair(proposal,execute) {
  if (proposal.originalFiles) {
    const original=await execute(proposal.originalFiles)
    if (!passes(original,proposal.originalTests)) throw Error('Original tests failed after applying the repair.')
  }
  const current=await execute(proposal.files)
  if (!passes(current,proposal.tests)) throw Error('Latest tests failed after applying the repair.')
  return current
}

module.exports={previewRepair,verifyRepair}
