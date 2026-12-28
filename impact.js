'use strict'
// Compare two recorded versions with a fixed set of test files. The runner
// executes only temporary copies. These runs never enter incident history.
const {isTest:pythonTest} = require('./core')
const {isJavaTest} = require('./java-files')
const {isNodeTest} = require('./node-files')
const testFile = name => pythonTest(name) || isJavaTest(name) || isNodeTest(name)

function complete(run) {
  if (!run || !Array.isArray(run.tests) || !run.tests.length || !Array.isArray(run.failed)) return false
  const ids=new Set(run.tests)
  return ids.size===run.tests.length && run.tests.every(t=>typeof t==='string' && t.length) &&
    run.failed.every(t=>ids.has(t)) && new Set(run.failed).size===run.failed.length &&
    run.status===(run.failed.length?'fail':'pass')
}

function changes(points) {
  const lines=[]
  let outside=false
  for (let i=1;i<points.length;i++) {
    const p=points[i], prev=points[i-1]
    const names=Object.keys(p.files).filter(n=>p.files[n]!==prev.files[n])
    if (!names.length) continue
    const evidence=p.manualLabel?null:p.claude
    lines.push('#'+p.id+'   '+p.origin+(evidence?' '+evidence.tool:'')+'   '+names.join(', '))
    if (!evidence) continue
    const alerts=(evidence.lines||[]).filter(row=>/Outside scope|incomplete|unavailable/i.test(row))
    if (alerts.length) {
      outside=true
      if (evidence.scope) lines.push('   Requested scope   '+evidence.scope)
      lines.push(...alerts.slice(0,5).map(row=>'   '+row))
      if (alerts.length>5) lines.push('   Open this checkpoint for more scope details.')
    }
  }
  return {lines,outside}
}

function summarize(label,run) {
  if (!complete(run)) return label+'   /   Incomplete. '+(run?.message||'Check test discovery and runner setup.')
  return label+'   /   '+(run.tests.length-run.failed.length)+' of '+run.tests.length+' passed'
}

async function reviewChanges(points,execute,token,checkFresh) {
  const base=points[0], last=points.at(-1)
  if (points.length<2 || !Number.isInteger(base.id) ||
      points.some((p,i)=>p.id!==base.id+i || p.segment!==last.segment))
    throw Error('Choose an earlier checkpoint in the current recording segment.')
  const names=Object.keys(base.files)
  if (!names.some(testFile)) throw Error('Include test files in the recording.')
  if (points.some(p=>Object.keys(p.files).length!==names.length || names.some(n=>typeof p.files[n]!=='string')))
    throw Error('The tracked files changed. Choose a different baseline.')
  const edits=names.filter(n=>last.files[n]!==base.files[n])
  const testEdits=edits.filter(testFile)
  const sourceChanged=edits.some(n=>!testFile(n))
  const originalTests={...last.files}
  for (const name of testEdits) originalTests[name]=base.files[name]
  if (Object.values(originalTests).reduce((n,s)=>n+Buffer.byteLength(s),0)>256*1024)
    throw Error('The combined copy exceeds 256 KiB. Choose a smaller recording.')

  function guard() {
    if (token.isCancellationRequested) throw Error('Cancelled')
    checkFresh()
  }
  async function run(files,stage) {
    guard()
    try {
      return await execute(files,token)
    } catch (e) {
      guard()
      throw Error(stage+' could not complete. '+e.message)
    }
  }
  const before=await run(base.files,'Baseline tests')
  const replay=sourceChanged?await run(originalTests,'Original tests on latest code'):before
  const current=testEdits.length?await run(last.files,'Latest tests'):replay
  guard()
  const history=changes(points)
  const comparable=complete(before) && complete(replay) && before.tests.length===replay.tests.length &&
    before.tests.every(t=>replay.tests.includes(t))
  const valid=comparable && complete(current)
  const regressions=comparable?replay.failed.filter(t=>!before.failed.includes(t)):[]
  const existing=comparable?replay.failed.filter(t=>before.failed.includes(t)):[]
  const fixed=comparable?before.failed.filter(t=>!replay.failed.includes(t)):[]
  const removed=valid?before.tests.filter(t=>!current.tests.includes(t)):[]
  const added=valid?current.tests.filter(t=>!before.tests.includes(t)):[]
  const masked=valid?regressions.filter(t=>!current.failed.includes(t)):[]
  const result={baseline:base.id,checkpoint:last.id,regressions,existing,fixed,removed,added,masked,testEdits}
  let status,headline,next
  if (!valid) {
    status='incomplete'
    headline='Comparison incomplete'
    next=comparable || !complete(before) || !complete(replay) ?
      'Correct incomplete runs before relying on these results.':
      'The same test files discovered different cases. Check how tests are collected.'
  } else if (masked.length) {
    status='masked'
    headline='Updated tests no longer flag a regression'
    next='Check the changed expectations against the requirement. A changed or removed test may hide a regression.'
  } else if (regressions.length) {
    status='regression'
    headline='Previously passing tests now fail'
    next=testEdits.length?'Review the changes to code and tests separately.':
      'Inspect the edits below. Preview recovery can check a repair in a copy.'
  } else if (testEdits.length || history.outside || current.failed.length) {
    status='review'
    headline='No new failures in the original tests'
    next=testEdits.length?'Review the test changes and any missing or newly failing checks.':
      history.outside?'Review the flagged scope changes below.':'Check the failures that were already present.'
  } else {
    status='clear'
    headline='All selected tests passed on the latest code'
    next='Only the selected files and tests were checked.'
  }
  const lines=[next,'',summarize('Earlier code with earlier tests',before),
    summarize('Latest code with earlier tests',replay)]
  if (testEdits.length) lines.push(summarize('Latest code with updated tests',current))
  function list(title,items) {
    if (!items.length) return
    lines.push('',title+' ('+items.length+')',...items.slice(0,20).map(t=>'   '+t))
    if (items.length>20) lines.push('   Plus '+(items.length-20)+' more')
  }
  list('New failures no longer reported by the updated tests',masked)
  list('New failures with the earlier tests',regressions.filter(t=>!masked.includes(t)))
  list('Already failing and still failing',existing)
  list('Now passing with the earlier tests',fixed)
  list('Changed test files',testEdits)
  list('Missing or renamed checks',removed)
  list('New or renamed checks',added)
  if (testEdits.length && complete(current)) list('Failures in the updated tests',current.failed)
  if (history.lines.length) lines.push('','Recorded edits in this comparison',
    'A checkpoint records an edit. The comparison measures the combined effect of all edits.',...history.lines)
  return {...result,status,headline,lines}
}

module.exports={reviewChanges,complete,testFile}
