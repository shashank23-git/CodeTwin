'use strict'
const {AdaptiveHints}=require('./adaptive-hints')
const {MistakeMemory}=require('./mistake-memory')

// One active exercise, in memory only. The comparison links reference existing
// checkpoints. Never serialize a submission, trace or test input into a session.
const approaches = new Map([
  ['Dictionary detected', 'dictionary lookup'],
  ['Nested loops detected', 'nested loops']
])

function observation(result) {
  if (typeof result.passed==='boolean') return result.passed ? 'pass' : 'fail'
  if (result.category==='pattern_review') return 'warning'
  if (result.category==='no_finding' || result.category==='unknown') return 'ungraded'
}

function compare(previous, current, kind, summary) {
  const before=previous.id, after=current.id
  if (before>=after || previous.source===current.source) return
  const from=previous.approach, to=current.approach
  if (from && to && from!==to) summary+=' Approach changed from '+from+' to '+to+'.'
  // Only name a line when a single replacement accounts for the entire
  // difference. The failing instruction and the edited line can be different.
  const a=previous.source.split(/\r?\n/), b=current.source.split(/\r?\n/)
  if (a.length===b.length) {
    const i=a.findIndex((s,i)=>s!==b[i])
    if (i!==-1 && a.every((s,j)=>j===i || s===b[j])) summary+=' Line '+(i+1)+' changed.'
  }
  return {kind,before,after,summary}
}

class ExerciseHistory {
  constructor(memory=new MistakeMemory()) {
    this.hints=new AdaptiveHints()
    this.memory=memory
  }
  reset() {
    this.last=undefined
    this.hints.reset()
  }
  // The owner supplies one history per recording. No feedback is written
  // to checkpoints. Only mistake categories survive a change of exercise.
  review(point,name,task,result) {
    const trajectory=this.observe(point,name,task,result)
    const coached=this.hints.adapt(point,name,task,result)
    const warn=result.passed===false || result.category==='pattern_review'
    if (warn && this.last) this.last.reminder??=this.memory.observe(name,task,result)
    const message=[coached.message,warn && this.last?.reminder].filter(Boolean).join('\n')
    return {...coached,message,trajectory}
  }
  observe(point,name,task,result) {
    const source=point.files[name]
    if (typeof source!=='string') return this.reset()
    const scope=JSON.stringify([point.segment,name,task])
    if (this.last?.scope!==scope) this.reset()
    const state=observation(result)
    // Preserve the last completed check across edits in progress. Do not
    // compare across a switch to an ambiguous or unrecognized submission.
    if (!state) {
      if (result.category!=='syntax') this.reset()
      return
    }
    const graded=state==='pass'||state==='fail'
    const symbol=result.symbol || (graded && task!=='auto' ? task : undefined)
    if (!symbol || (graded && task==='auto' && !result.detected)) return this.reset()
    const key=JSON.stringify([result.detected,symbol,graded])
    const old=this.last
    const cur={scope,key,id:point.id,source,state,approach:result.strategy||approaches.get(result.approach),
      warning:state==='warning' ? JSON.stringify([result.pattern,result.issue]) : undefined}
    this.last=cur
    if (!old || old.key!==key || old.id>cur.id) return
    if (old.source===source) {
      if (old.state===state && old.warning===cur.warning) {
        this.last=old
        return old.link
      }
      return
    }
    if (old.id===cur.id) return
    if (state==='fail' && old.state==='pass') {
      cur.link=compare(old,cur,'regression','Last pass #'+old.id+'. First failed check #'+cur.id+'.')
    } else if (state==='fail' && old.state==='fail') {
      if (old.link?.kind==='regression') cur.link=old.link
      else if (cur.approach && old.approach && old.approach!==cur.approach)
        cur.link=compare(old,cur,'approach','Both #'+old.id+' and #'+cur.id+' failed.')
    } else if (state==='pass' && old.state==='fail') {
      const label=old.link?.kind==='regression' ? 'Passing again' : 'Passed'
      cur.link=compare(old,cur,'recovered',label+' at #'+cur.id+'. Last failed check #'+old.id+'.')
    } else if (state==='pass' && cur.approach && old.approach && old.approach!==cur.approach) {
      cur.link=compare(old,cur,'approach','Both #'+old.id+' and #'+cur.id+' passed.')
    } else if (state==='warning') {
      cur.link=old.warning===cur.warning ? old.link :
        compare(old,cur,'warning','New static warning at #'+cur.id+' compared with #'+old.id+'. No tests ran.')
    } else if (state==='ungraded' && old.state==='warning') {
      cur.link=compare(old,cur,'cleared','Warning from #'+old.id+' no longer detected at #'+cur.id+'. No tests ran.')
    } else if (state==='ungraded' && cur.approach && old.approach && old.approach!==cur.approach) {
      cur.link=compare(old,cur,'approach','Comparing #'+old.id+' with #'+cur.id+'. No tests ran.')
    }
    return cur.link
  }
}

module.exports={ExerciseHistory}
