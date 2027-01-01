'use strict'
// Only the current recording holds this state. Exercise data, consent and
// traces never go to the history store. Completed project checks use runs.
const core = require('./core')
const {ExerciseHistory}=require('./exercise-history')
const {comparisonChange} = require('./comparison-change')
const {isJavaTest} = require('./java-files')
const {isNodeTest} = require('./node-files')
const isTest = n => core.isTest(n) || isJavaTest(n) || isNodeTest(n)
const empty = {hints:[],trace:[],failed:[],streak:0}

function comparisonHint(before,after,names) {
  const c=comparisonChange(before,after,names)
  if (c) return c.name+':'+c.line+' changed from '+c.from+' '+c.value+' to '+c.to+' '+c.value+
    '. What should happen exactly at '+c.value+'?'
}

function projectFeedback(point,result,previous) {
  const {status,failed,tests}=result
  if (!['pass','fail'].includes(status)||!Array.isArray(tests)||!tests.length||
      !Array.isArray(failed)||failed.some(n=>!tests.includes(n))||
      (status==='pass')!==(!failed.length))
    return {...empty,status:'incomplete',message:result.message||'The test run was incomplete.'}
  if (!failed.length) return {...empty,status:'passed',
    message:tests.length+(tests.length===1?' test passed.':' tests passed.')}

  const base=previous?.point
  const edits=base ? Object.keys(point.files).filter(n=>point.files[n]!==base.files[n]) : []
  const testsChanged=edits.some(isTest) || (base &&
    (tests.length!==previous.result.tests.length || tests.some(n=>!previous.result.tests.includes(n))))
  const newFailure=base && !testsChanged && failed.find(name=>
    previous.result.tests.includes(name) && !previous.result.failed.includes(name))
  const first=newFailure||failed[0]
  const label=newFailure?'Passed at #'+base.id+', failing now':'Failing'
  const message=label+' · '+first+(failed.length>1?' (+'+(failed.length-1)+' more)':'')
  const hints=[]
  if (testsChanged) hints.push('Tests changed since #'+base.id+'. Check the new expectations before blaming a source edit.')
  const sources=edits.filter(n=>!isTest(n))
  if (sources.length && !testsChanged) {
    const clue=comparisonHint(base.files,point.files,sources)
    hints.push(clue||'Compare '+sources.slice(0,3).join(', ')+' with checkpoint #'+base.id+
      '. Which changed branch does this test exercise?')
  }
  if (!hints.length) hints.push('Run this case with the smallest input that still fails. What did the test expect?')
  if (hints.length<2) hints.push(newFailure?
    'Preview recovery to test a repair in temporary copies. Check the diff before applying it.':
    'Compare with a checkpoint where this same test passed. Did the input, output or expectation change?')
  return {...empty,status:'failed',message,hints,failed:[...failed],
    streak:!testsChanged&&previous?.view.primary===first?previous.view.streak+1:1,primary:first}
}

function exerciseFeedback(result,previous) {
  const {message,task,category,detected,symbol}=result
  const view={...empty,message,task,detected,symbol}
  if (result.strategy) view.strategy=result.strategy
  if (result.counterexample) view.counterexample=result.counterexample
  if (category==='no_finding' || (category==='unknown' && result.strategy && symbol))
    return {...view,status:'ungraded',category}
  if ((category==='pattern_review'||result.passed===false)&&Array.isArray(result.logicPath))
    view.logicPath=result.logicPath.slice(0,8).filter(step=>typeof step==='string')
  if ((category==='pattern_review'||result.passed===false)&&Array.isArray(result.alternativePath))
    view.alternativePath=result.alternativePath.slice(0,4).filter(step=>typeof step==='string')
  if (category==='pattern_review') return {...view,status:'advisory',category,pattern:result.pattern,
    hints:result.hints,trace:result.trace,evidence:result.evidence}
  if (result.passed===true) return {...view,status:'passed'}
  if (result.passed!==false) return {...view,status:'incomplete'}
  const prior=previous?.result
  const repeated=prior && prior.detected===detected && prior.symbol===symbol &&
    prior.category===category && prior.input===result.input
  if (result.evidence) view.evidence=result.evidence
  return {...view,status:'failed',hints:result.hints||[],trace:result.trace||[],
    streak:repeated?previous.view.streak+1:1}
}

class LiveReview {
  constructor(makeToken,store) {
    this.newRecording()
    this.makeToken=makeToken
    this.store=store
    this.feedback=null
    this.testNotice=''
  }
  newRecording() {
    this.exerciseHistory=new ExerciseHistory()
    this.manualHistory=new ExerciseHistory(this.exerciseHistory.memory)
  }
  // Hooks and manual labels can arrive after a run. Decorate the raw
  // feedback at display time so a relabel never executes code again.
  get view() {
    const {point,feedback}=this
    if (!point || feedback?.mode!=='tests' || feedback.point!==point.id ||
        feedback.status==='waiting' || feedback.status==='checking') return feedback
    const lines=[]
    if (this.testNotice) lines.push(this.testNotice)
    if (point.manualLabel) {
      if (point.origin==='AI (manual)') lines.push('AI edit (manual label)')
    } else if (point.claude) {
      const outside=point.claude.lines?.some(row=>row.endsWith(' \u00b7 Outside scope'))
      lines.push(outside?'Claude edit / Outside scope':'Claude edit')
    }
    if (!lines.length) return feedback
    return {...feedback,message:[...lines,feedback.message].join('\n')}
  }
  start(recorder,options,execute,historyHint) {
    this.stop()
    this.recorder=recorder
    this.options=options
    this.execute=execute
    this.historyHint=historyHint
    this.sync()
  }
  stop() {
    this.exerciseHistory.reset()
    this.manualHistory.reset()
    this.active?.cancel()
    this.recorder=this.previous=this.point=this.options=this.execute=this.historyHint=undefined
    this.feedback=null
    this.testNotice=''
  }
  // Manual checks take priority. Wait for cancelled workers to clean up
  // before starting a different process, including after a quick restart.
  interrupt() {
    if (this.active) {
      this.active.cancel()
      this.point=undefined
    }
    return this.running
  }
  sync() {
    if (!this.recorder) return
    const session=this.recorder.session
    if (session.state!=='recording') return this.stop()
    const point=session.events.at(-1)
    if (this.point===point && !this.recorder.pending) return
    this.active?.cancel()
    this.point=this.recorder.pending ? undefined : point
    this.due=Date.now()+700
    this.feedback={...this.options,...empty,status:'waiting',point:point.id,message:'Waiting for a stable save.'}
    if (!this.point) return
    if (this.options.mode==='tests') {
      const first=session.events.find(e=>e.segment===point.segment)
      const changed=Object.keys(point.files).some(n=>isTest(n) && point.files[n]!==first.files[n])
      this.testNotice=changed?'Tests changed since #'+first.id+'. Use Review changes to run the original tests.':''
    }
    if (this.previous?.point.segment!==point.segment) this.previous=undefined
    if (!this.previous) return
    // Unrelated saves in an exercise recording and identical manual captures
    // should not re-run the same code or inflate a student's attempt count.
    const old=this.previous.point
    const names=this.options.mode==='exercise'?[this.options.name]:Object.keys(point.files)
    if (names.every(name=>old.files[name]===point.files[name])) this.feedback={...this.previous.view,point:point.id}
  }
  tick(busy) {
    this.sync()
    const point=this.point
    if (!point||busy||this.running||this.feedback.status!=='waiting'||Date.now()<this.due) return
    const token=this.active=this.makeToken()
    this.feedback={...this.feedback,status:'checking',message:'Checking the saved copy…'}
    this.running=this.check(point,token).finally(()=>{
      this.active=undefined
      this.running=undefined
    })
  }
  current(point,token) {
    if (token.isCancellationRequested||this.point!==point||!this.recorder) return false
    const {session}=this.recorder
    if (session.state!=='recording'||point!==session.events.at(-1)) return false
    // A save may arrive between the two watcher polls or while tests run.
    let disk
    try {disk=this.recorder.read()} catch {return false}
    return Object.keys(point.files).every(n=>disk[n]===point.files[n])
  }
  // A manual run or verified repair can satisfy the outstanding live check.
  // Exercise requests must also match the selected file and task.
  accept(point,result,manual=false,exercise) {
    const project=this.options?.mode==='tests'
    if (manual) {
      if (exercise) {
        if (this.options?.mode!=='exercise' || this.options.name!==exercise.name ||
            this.options.task!==exercise.task) return
      } else if (!project) return
      this.sync()
      if (point!==this.point) return
    }
    const previous=this.previous
    if (!project) result=this.exerciseHistory.review(point,this.options.name,this.options.task,result)
    const feedback=project?projectFeedback(point,result,previous):exerciseFeedback(result,previous)
    if (!project && result.trajectory) {
      feedback.trajectory=result.trajectory
      if (result.trajectory.kind==='cleared' && result.category==='unknown' && !result.strategy) {
        feedback.status='ungraded'
        feedback.message='No supported pattern issue found. Correctness is unverified.'
      }
    }
    if (project && feedback.status==='failed' && this.historyHint) {
      const match=this.historyHint(this.recorder.session,point.files,feedback.failed)
      if (match) {
        feedback.message=match.message+'\n'+feedback.message
        feedback.hints=[match.hint,...feedback.hints]
      }
    }
    const sameFailure=project ? feedback.primary && feedback.primary===previous?.view.primary :
      feedback.streak>1 && previous?.point.files[this.options.name]===point.files[this.options.name]
    if (manual && sameFailure && (!project || previous.point===point))
      feedback.streak=previous.view.streak
    if (feedback.status!=='incomplete' && project && !manual) this.store(point,result)
    this.feedback={...this.options,point:point.id,...feedback}
    if (feedback.status!=='incomplete') this.previous={point,result,view:this.feedback}
    else if (!project && result.category!=='syntax') this.previous=undefined
    return result
  }
  async check(point,token) {
    try {
      if (!this.current(point,token)) return
      const result=await this.execute(point.files,token)
      if (!this.current(point,token)) return
      this.accept(point,result)
    } catch (err) {
      if (this.current(point,token)) this.feedback={...this.options,...empty,point:point.id,status:'incomplete',
        message:String(err.message||'Check failed.').slice(0,360)}
    } finally {
      if (!token.isCancellationRequested&&this.feedback?.status==='checking') {
        this.point=undefined
        this.sync()
      }
    }
  }
}

module.exports={LiveReview,projectFeedback,exerciseFeedback}
