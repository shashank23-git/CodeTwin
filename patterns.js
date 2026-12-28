'use strict'
// Build this index only on request. Retain compact evidence, never a second
// copy of the session's source files, prompts or hook payloads.
const {createHash}=require('node:crypto')
const {summarize}=require('./incidents')
const {comparisonChange}=require('./comparison-change')
const {complete,testFile}=require('./impact')

function version(session,files) {
  const tests=Object.keys(files).filter(testFile).sort().map(n=>[n,files[n]])
  if (!tests.length) return null
  return createHash('sha256').update(JSON.stringify([session.runner||'auto',session.projectHash||'',tests])).digest('hex')
}

function edit(point,previous) {
  const files=Object.keys(point.files).filter(n=>point.files[n]!==previous.files[n])
  const sources=files.filter(n=>!testFile(n))
  const claude=!point.manualLabel && !!point.claude
  const outside=claude && !!point.claude.lines?.some(s=>s.endsWith('Outside scope'))
  const manualAI=!!point.manualLabel && point.origin==='AI (manual)'
  const origin=claude?'Claude '+point.claude.tool:point.manualLabel?point.origin:
    point.reason==='Verified recovery'?'CodeTwin recovery':point.reason==='Undo recovery'?'Undo':'Unknown'
  const boundary=comparisonChange(previous.files,point.files,sources)
  return {files,sources,claude,outside,manualAI,origin,boundary}
}

function indexHistory(sessions) {
  const suites=new Map(), bySession=new Map()
  let skipped=0
  for (const s of sessions) {
    if (!s || s.example || !Number.isFinite(s.start) || !Array.isArray(s.events)) {skipped++;continue}
    if (!s.runs?.length) continue
    const points=new Map()
    bySession.set(s.start,points)
    for (const r of s.runs) {
      const p=s.events[r?.checkpoint]
      if (!p?.files || !Number.isSafeInteger(p.id) || p.id!==r.checkpoint || !complete(r) ||
          !Number.isFinite(r.at) || r.skipped?.length || r.unknown?.length) continue
      let item=points.get(p.id)
      if (!item) {
        const prev=s.events[p.id-1]
        const change=prev && prev.segment===p.segment ? edit(p,prev):null
        item={key:version(s,p.files),segment:p.segment,change,runs:[]}
        points.set(p.id,item)
      }
      if (!item.key) continue
      item.runs.push(r)
      if (!suites.has(item.key)) suites.set(item.key,[])
      suites.get(item.key).push({start:s.start,runs:[r]})
    }
  }
  const groups=[]
  for (const [key,runs] of suites) {
    const seen=new Set()
    for (const group of summarize(runs)) {
      const first=group.attempts[0], last=group.attempts.at(-1)
      const points=bySession.get(first.start)
      const point=points.get(first.checkpoint)
      const before=points.get(first.checkpoint-1)
      // Only an adjacent tested pass supports an association with one edit.
      const adjacent=before?.key===key && before.segment===point.segment
      const prior=adjacent && before.runs.filter(r=>r.at<=first.at && r.tests.includes(group.test)).at(-1)
      const change=point.change
      const linked=!!(prior && !prior.failed.includes(group.test) && change?.sources.length &&
        !point.runs.some(r=>r.at<first.at && r.tests.includes(group.test)))
      const pass=group.resolved
      const retry=bySession.get(last.start).get(last.checkpoint)
      const fix=pass && bySession.get(pass.start).get(pass.checkpoint)
      const comparable=pass && pass.start===last.start && pass.checkpoint>last.checkpoint &&
        retry.segment===fix.segment
      const fixLink=comparable?{start:last.start,before:last.checkpoint,point:pass.checkpoint}:null
      const fixEdit=comparable && pass.checkpoint===last.checkpoint+1 ? fix.change:null
      groups.push({...group,key,recurrence:seen.has(group.test),change,linked,fixLink,fixEdit})
      seen.add(group.test)
    }
  }
  groups.sort((a,b)=>a.attempts[0].at-b.attempts[0].at)
  return {groups,skipped}
}

function time(ms) {
  return new Date(ms).toLocaleString('en-GB',{day:'2-digit',month:'short',year:'numeric',
    hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})
}

function reminders(index) {
  const fixes=new Map()
  for (const g of index.groups) {
    if (!g.fixEdit?.sources.length) continue
    const {start,before,point}=g.fixLink
    const c=g.fixEdit.boundary
    const location=c ? c.name+' line '+c.line+' ('+c.from+' '+c.value+' to '+c.to+' '+c.value+')':
      g.fixEdit.sources.slice(0,2).join(', ')
    fixes.set(g.key+'|'+g.test,{message:'Previously fixed   /   '+g.test,
      hint:'This test passed after changes to '+location+' on '+time(g.resolved.at)+
        '. Open Incidents to compare #'+before+' to #'+point+' in the session started '+time(start)+'.'})
  }
  return (session,files,failed)=>{
    if (!failed.length || !fixes.size) return
    const key=version(session,files)
    for (const id of failed) {
      const match=fixes.get(key+'|'+id)
      if (match) return match
    }
  }
}

function report({groups,skipped}) {
  const summary={incidents:groups.length,recurrences:0,retries:0,resolved:0,open:0,
    claude:0,manualAI:0,outside:0}
  const patterns=new Map(), recurring=new Map(), boundaries=new Map()
  let unchanged=0, recovery=0
  for (const g of groups) {
    summary[g.resolved?'resolved':'open']++
    summary.retries+=g.attempts.length-1
    const first=g.attempts[0]
    for (let i=1;i<g.attempts.length;i++) {
      const a=g.attempts[i-1],b=g.attempts[i]
      if (a.start===b.start && a.checkpoint===b.checkpoint) unchanged++
    }
    if (g.fixEdit?.origin==='CodeTwin recovery') recovery++
    if (g.recurrence) {
      summary.recurrences++
      const k=g.key+'|'+g.test
      const entry=recurring.get(k)||{test:g.test,count:0}
      entry.count++
      recurring.set(k,entry)
    }
    if (g.linked && g.change.boundary) {
      const b=g.change.boundary
      const label=b.name+' changed from '+b.from+' '+b.value+' to '+b.to+' '+b.value
      if (!boundaries.has(label)) boundaries.set(label,{starts:new Set(),value:b.value})
      boundaries.get(label).starts.add(first.start)
    }
    if (!g.linked) continue
    const c=g.change
    if (c.claude) summary.claude++
    if (c.manualAI) summary.manualAI++
    if (c.outside) summary.outside++
    if (!c.claude && !c.manualAI) continue
    for (const file of c.sources) {
      const label=c.origin+(c.outside?' outside scope':'')+' in '+file
      if (!patterns.has(label)) patterns.set(label,new Set())
      patterns.get(label).add(first.start)
    }
  }
  const lines=[],links=[]
  function add(text,ref) {
    lines.push(text.replace(/[\r\n]/g,' '))
    if (ref) links.push({line:lines.length,...ref})
  }
  const count=(n,one,many=one+'s')=>n+' '+(n===1?one:many)
  add(count(summary.incidents,'incident')+'    /    '+summary.open+' open    /    '+summary.resolved+' resolved')
  add(count(summary.recurrences,'return')+' after a pass    /    '+count(summary.retries,'failed retry','failed retries'))
  if (skipped) add('Unreadable recordings skipped   /   '+skipped)
  if (!groups.length) add('No confirmed failures in saved test runs for this folder.')
  else {
    add('Only matching test names, test files and runners are compared. A retry stays in the same incident until a pass.')
    add('')
    add('@@ Debugging patterns')
    add(count(unchanged,'failed retry','failed retries')+' at the same checkpoint.')
    if (recovery) add(count(recovery,'test')+' passed immediately after a CodeTwin recovery.')
    for (const [label,{starts,value}] of boundaries)
      if (starts.size>1) add(label+' before failures in '+starts.size+' sessions. Check just below, at and above '+value+'.')
    for (const {test,count} of [...recurring.values()].sort((a,b)=>b.count-a.count).slice(0,5))
      add('Returned after a pass '+count+' time'+(count===1?'':'s')+'   /   '+test)
    if (unchanged>=2) add('Before rerunning unchanged code, inspect the failing input and the last passing change below.')
    add('')
    add('@@ AI edits between a pass and a failure')
    add('Claude   '+summary.claude+'    /    Outside scope   '+summary.outside+'    /    Manually labeled AI   '+summary.manualAI)
    add('Counts use adjacent checkpoints in the same recording segment. Timing alone cannot establish cause.')
    for (const [label,starts] of patterns)
      if (starts.size>1) add(label+' preceded failures in '+starts.size+' sessions.')
    if (summary.outside) add('Check the requested scope against the changed files before accepting the next edit.')
    add('')
    add('@@ Checkpoint history   /   Newest first')
  }
  for (const g of [...groups].reverse()) {
    const first=g.attempts[0], c=g.change
    add('')
    add('@@ '+(g.resolved?'Resolved':'Open')+(g.recurrence?'   /   Returned after a pass':'')+'   /   '+g.test)
    add('Session started '+time(first.start))
    for (const [i,a] of g.attempts.entries())
      add((i?'Retry':'Failed')+'   '+time(a.at)+'   #'+a.checkpoint)
    if (c?.files.length) {
      const label=g.linked?'After '+c.origin+(c.outside?' / Outside scope':''):'Recorded change'
      add('View edit   /   '+label+'   /   '+c.files.join(', '),
        {start:first.start,before:first.checkpoint-1,point:first.checkpoint})
    }
    if (g.resolved) add('PASS   '+time(g.resolved.at)+'   #'+g.resolved.checkpoint)
    if (g.fixLink) add('View changes before the pass   /   #'+g.fixLink.before+' to #'+g.fixLink.point+
      (g.fixEdit?.sources.length?'   /   '+g.fixEdit.sources.join(', '):''),g.fixLink)
  }
  return {groups:groups.map(({test,attempts,resolved})=>({test,attempts,resolved})),summary,lines,links}
}

module.exports={indexHistory,reminders,report}
