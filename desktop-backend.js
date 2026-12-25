'use strict'
// One process per desktop window. Messages over local pipes only.
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const { createHash } = require('node:crypto')
const { scopeReport } = require('./scope-report')
const { Recorder, listFiles } = require('./desktop-recorder')
const { checkedScope } = require('./source-files')
const { History } = require('./history')
const { prepare } = require('./apply')
const { run } = require('./worker')
const engine = require('./engine')
const {javaState,javaStrategy,runJava} = require('./java-support')
const core = require('./core')
const { summarize } = require('./incidents')
const { connect } = require('./claude-skill/desktop-hooks/claude-channel')
const { Evidence } = require('./claude-skill/desktop-hooks/claude-evidence')
const python = process.env.CODETWIN_PYTHON || (process.platform==='win32'?'python':'python3')
const base = path.resolve(process.env.CODETWIN_DESKTOP_DATA || path.join(os.homedir(),'.codetwin','desktop'))
const need = (test, message) => { if (!test) throw Error(message) }
const same = (a,b) => JSON.stringify(a)===JSON.stringify(b)
let recorder, session, root, pending, undo, storage, job, writing=false, fault=''
let link, connecting=false, closed=false
function disconnect(){
  const old=link
  link=undefined
  if(old){
    old.evidence.clear()
    old.channel.close()
  }
}
function receive(owner,event){
  if(!link||link.evidence!==owner||writing||session.state!=='recording')return
  try{
    if(!owner.accept(event))return
    const points=session.events
    const point=points.findLast(p=>p.claude?.id===event.id)
    if(!point)return
    pending=undefined
    try{
      const {lines}=scopeReport(points[point.id-1].files,point.files,link.scope,python,2200)
      point.claude.lines=lines.slice(0,60).map(line=>line.slice(0,400))
      if(lines.length>60)point.claude.lines.push('More results available under Scope.')
    }catch{
      point.claude.lines=['Automatic review unavailable. Use Scope to retry.']
    }
    point.claude.scope=link.scope
    recorder.save()
  }catch(e){
    fault='Claude link stopped. '+e.message
    disconnect()
  }finally{
    if(session.state!=='recording')disconnect()
  }
}
function project(folder) {
  const real=fs.realpathSync(folder)
  need(fs.statSync(real).isDirectory(),'Select a project directory.')
  const relative=path.relative(real,base)
  need(path.isAbsolute(relative)||relative==='..'||relative.startsWith('..'+path.sep),'Choose a project separate from CodeTwin storage.')
  const dir=path.join(base,createHash('sha256').update(real).digest('hex'))
  return {real,dir,history:new History(dir)}
}
function state(){
  if(!session)return {state:'idle',events:[]}
  const s=session
  return {start:s.start,state:s.state,root,example:!!s.example,interrupted:!!s.interrupted,
    claudeLinked:!!link,claudeScope:link?.scope,settings:link?.channel.settings,
    ...javaState(s.events[0].files),files:Object.keys(s.events[0].files),pythonOnly:Object.keys(s.events[0].files).every(core.safeName),
    error:fault||recorder?.error||'',
    events:s.events.map(({id,segment,origin,at,reason,changed,claude})=>({id,segment,origin,at,reason,changed,claude})),
    canApply:!!pending&&pending.last===s.events.at(-1)&&s.state==='recording',
    canUndo:!!undo&&s.state==='recording',runs:s.runs||[]}
}
function token(){
  const handlers=new Set()
  return {isCancellationRequested:false,
    onCancellationRequested(handler){handlers.add(handler);return {dispose:()=>handlers.delete(handler)}},
    cancel(){this.isCancellationRequested=true;for(const fn of handlers)fn()}}
}
function poll(){
  if(!recorder || session.state!=='recording' || writing)return
  try{
    if(recorder.poll() || session.state!=='recording') pending=undefined
  }catch(e){
    pending=undefined
    fault=e.message
    core.pause(session)
  }finally{if(session.state!=='recording')disconnect()}
}
function diff(a,b){
  const lines=[]
  for(const name of Object.keys(b)) {
    if(a[name]===b[name])continue
    lines.push('@@ '+name)
    const x=(a[name]||'').split('\n'),y=b[name].split('\n')
    let first=0,l=x.length,r=y.length
    while(first<l&&first<r&&x[first]===y[first])first++
    while(l>first&&r>first&&x[l-1]===y[r-1]){l--;r--}
    lines.push('   Line '+(first+1))
    for(let i=first;i<Math.min(l,first+100);i++)lines.push('- '+x[i].slice(0,600))
    for(let i=first;i<Math.min(r,first+100);i++)lines.push('+ '+y[i].slice(0,600))
    if(l-first>100||r-first>100)lines.push('   Additional lines omitted')
  }
  return lines.join('\n')||'No differences between these checkpoints.'
}
function fresh(last){
  if(recorder&&session.state==='recording'){
    need(last===session.events.at(-1)&&same(recorder.read(),last.files),'Files changed. Wait for the next checkpoint and review again.')
  }
}
function recordResult(point,result){
  if(!recorder||session.state!=='recording')return
  const {status,tests,failed}=result
  ;(session.runs??=[]).push({at:Date.now(),checkpoint:point.id,status,tests,failed})
  recorder.save()
}
async function handle(q){
  if(q.op==='state')return state()
  if(q.op==='cancel'){
    need(!writing,'Wait for verification before closing.')
    job?.cancel()
    return {}
  }
  need(!job&&!connecting,'A check or connection is in progress.')
  if(q.op==='list'){
    const {real,history}=project(q.root)
    return {files:listFiles(real),sessions:history.list(),root:real}
  }
  if(['start','open','demo','delete'].includes(q.op)){
    need(!session||session.state==='stopped','Stop the current recording first.')
    if(q.op==='demo'){
      recorder=root=storage=undefined
      session=require('./example').checkout(require('./fixture.json'),q.kind||'overlap')
      core.stop(session)
    }else{
      const {real,dir,history}=project(q.root)
      if(q.op==='delete'){
        need(q.approved===true,'Confirm removal of this recording.')
        history.delete(q.start)
        if(root===real&&session?.start===q.start)session=recorder=undefined
        return state()
      }
      if(q.op==='start'){
        const next=new Recorder(real,q.names,dir)
        next.start()
        recorder=next
        session=next.session
      }else{
        const saved=history.load(q.start)
        session=saved
        recorder=undefined
      }
      root=real;storage=dir
    }
    pending=undo=undefined;fault=''
    return state()
  }
  need(session,'Select a project first.')
  const s=session
  if(q.op==='claudeDisconnect'){
    disconnect()
    return state()
  }
  if(q.op==='claudeConnect'){
    need(q.approved===true,'Approve the temporary Claude Code connection first.')
    need(recorder&&s.state==='recording'&&!link,'Start a recording or disconnect the previous link first.')
    const names=Object.keys(s.events[0].files)
    const scope=checkedScope(q.scope||'',names)
    const evidence=new Evidence(recorder)
    connecting=true
    try{
      const channel=await connect(storage,root,names,event=>receive(evidence,event))
      if(closed||s.state!=='recording'){channel.close();throw Error('Recording stopped.')}
      link={evidence,channel,scope}
      fault=''
      return state()
    }finally{connecting=false}
  }
  if(['pause','resume','stop','checkpoint'].includes(q.op)){
    need(recorder&&s.state!=='stopped','This session is read-only.')
    if(q.op==='resume')need(s.state==='paused','Pause the recording first.')
    if(q.op==='checkpoint')need(s.state==='recording','Resume first.')
    pending=undefined;fault=''
    if(q.op!=='checkpoint')disconnect()
    try{recorder[q.op==='checkpoint'?'manual':q.op]()}
    finally{if(s.state!=='recording')disconnect()}
    return state()
  }
  const last=s.events.at(-1), selected=s.events[q.point??last.id]
  need(selected,'Missing checkpoint.')
  if(q.op==='label'){
    need(recorder&&s.state==='recording'&&selected.changed.length,'Choose a recorded edit.')
    need(['Human','AI','Unknown'].includes(q.origin),'Invalid origin.')
    selected.origin=q.origin==='Unknown'?q.origin:q.origin+' (manual)'
    selected.manualLabel=true
    recorder.save()
    return state()
  }
  if(q.op==='compare'||q.op==='scope'){
    const prev=s.events[q.before??selected.id-1]
    const match=prev&&selected.segment===prev.segment
    if(q.op==='compare'){
      if(!match)return {diff:'Baseline for this recording segment.\n\n'+Object.keys(selected.files).join('\n')}
      return {diff:diff(prev.files,selected.files)}
    }
    need(match,'Select a change in the same recording segment.')
    return scopeReport(prev.files,selected.files,q.scope||'',python)
  }
  need(q.approved===true,'Explicit approval required for this operation.')
  if(q.op==='incidents'){
    need(root,'Open a recorded project first.')
    const db=new History(storage)
    return {groups:summarize(db.list().map(id=>{const {start,runs}=db.load(id);return {start,runs}}))}
  }
  need(s.state!=='paused','Resume before running checks.')
  const {javaOnly,javaTestable}=javaState(last.files)
  need(Object.keys(last.files).every(core.safeName)||javaOnly,
    'For tests and recovery select only Python or only Java files. Use Scope to review mixed recordings.')
  if(javaOnly){
    need(q.op!=='exercise','Exercises require a Python-only recording.')
    need(javaTestable,'Select Java sources and a *Test.java class with a main method.')
  }
  const execute=(files,token)=>javaOnly?runJava(files,token):run(files,python,token)
  if(q.op==='undo'){
    need(undo&&recorder&&s.state==='recording','No recovery to undo here.')
    fresh(last)
    link?.evidence.clear()
    undo.undo()
    undo=pending=undefined
    core.capture(s,recorder.read(),'Undo recovery',Date.now(),true)
    recorder.save()
    return state()
  }
  const active=job=token()
  try{
    fresh(last)
    if(q.op==='exercise'){
      need(core.safeName(q.name)&&Object.hasOwn(last.files,q.name),'Select a tracked exercise file.')
      need(['two_sum','second_largest'].includes(q.task),'Unsupported exercise.')
      const r=await run({'student.py':last.files[q.name]},python,active,q.task)
      fresh(last)
      return r
    }
    if(q.op==='test'){
      const r=await execute(last.files,active)
      recordResult(last,r)
      return {...r,checkpoint:last.id}
    }
    if(q.op==='preview'){
      pending=undefined
      const first=q.baseline??s.events.find(e=>e.segment===last.segment).id
      need(Number.isInteger(first)&&first>=0&&first<last.id,'Select a baseline before the most recent change.')
      const events=s.events.slice(first)
      const r=await engine.search(events,f=>execute(f,active),()=>active.isCancellationRequested,python,javaOnly?javaStrategy:undefined)
      need(s.state!=='paused','Recording was interrupted. Review again after resuming.')
      fresh(last)
      if(r.files&&recorder&&s.state==='recording')pending={last,files:r.files,tests:r.tests}
      return {verified:!!r.files,reason:r.reason,log:r.log,tests:r.tests||[],checkpoint:last.id,
        diff:r.files?diff(last.files,r.files):'',canApply:!!pending}
    }
    if(q.op==='apply'){
      need(recorder&&s.state==='recording'&&pending?.last===last,'Request a fresh verified preview first.')
      need(s.events.length<=118,'Start a new recording before applying.')
      const proposal=pending
      pending=undefined
      const tx=prepare(root,last.files,proposal.files,storage,javaOnly)
      link?.evidence.clear()
      writing=true
      let outcome
      await tx.apply(async()=>{
        outcome=await execute(proposal.files)
        return outcome.status==='pass'&&same([...outcome.tests].sort(),[...proposal.tests].sort())
      })
      undo=tx
      const point=core.capture(s,proposal.files,'Verified recovery',Date.now(),true)
      recordResult(point,outcome)
      return {...state(),backup:tx.restorePoint}
    }
    throw Error('Unknown action.')
  }finally{job=undefined;writing=false}
}
const timer=setInterval(poll,500)
const input=readline.createInterface({input:process.stdin,crlfDelay:Infinity})
input.on('line',async line=>{
  let q
  try{
    q=JSON.parse(line)
    const data=await handle(q)
    process.stdout.write(JSON.stringify({id:q.id,ok:true,data})+'\n')
  }catch(e){process.stdout.write(JSON.stringify({id:q?.id,ok:false,error:e.message})+'\n')}
})
input.on('close',()=>{
  closed=true
  disconnect()
  clearInterval(timer)
  if(!writing)job?.cancel()
  if(recorder&&!writing&&session.state!=='stopped')try{recorder.stop()}catch{}
})
