'use strict'

// Keep the original two questions on the first attempt. A retry gets a
// concrete prediction, then a check against the current checkpoint's evidence.
function questions(result,stage) {
  const {counterexample:example,evidence,hints}=result
  const line=evidence?.line
  if (result.pattern==='binary_search' && Array.isArray(example?.values) && line) {
    const data='['+example.values.join(', ')+']'
    if (stage===2) return [
      'In ascending '+data+', which index holds '+example.target+'?',
      'After line '+line+', would the search still include that index?'
    ]
    return [
      'Suppose the target is at index '+example.index+' in '+data+'. Which indices remain after line '+line+'?',
      'With '+evidence.after+' and the upper bound '+(example.inclusive?'included':'excluded')+
        ', could you still reach index '+example.index+'?'
    ]
  }
  if (line && evidence.before && evidence.after) {
    if (stage===2) return [
      'Starting with '+evidence.before+', what would you predict immediately after line '+line+'?',
      hints[1]
    ]
    return [
      'Before line '+line+' you have '+evidence.before+'. What must still be true after this step?',
      'Compare your prediction with '+evidence.after+'. What does that mean for the next step?'
    ]
  }
  const input=result.input
  if (result.passed===false && input) {
    if (stage===2) return [
      'For '+input+', which branch would you expect your last edit to affect?',
      hints[1]
    ]
    return [
      hints[1],
      'Trace '+input+' one step at a time. Where does the first value differ from your prediction?'
    ]
  }
  return hints
}

class AdaptiveHints {
  #last
  reset() { this.#last=undefined }
  adapt(point,name,task,result) {
    const source=point.files[name]
    const scope=JSON.stringify([point.segment,name,task])
    const last=this.#last
    if (last && last.scope===scope && result.category==='syntax' && point.id>=last.id) return result
    const warning=result.category==='pattern_review'
    const symbol=result.symbol || (task!=='auto' && task!=='patterns' ? task : undefined)
    if (typeof source!=='string' || !symbol || result.hints?.length!==2 ||
        (warning ? !result.pattern || !result.issue : result.passed!==false || !result.category)) {
      this.reset()
      return result
    }
    const issue=JSON.stringify([symbol,result.detected,result.strategy,result.category,
      result.pattern,result.issue,result.input,result.category==='runtime_error' ? result.actual : undefined])
    let stage=1
    if (last && last.scope===scope && last.issue===issue && point.id>=last.id) {
      if (source===last.source) stage=last.stage
      else if (point.id>last.id) stage=Math.min(3,last.stage+1)
    }
    // Only one in-memory source reference. Never retain traces or prior hints.
    this.#last={scope,issue,source,id:point.id,stage}
    if (stage===1) return result
    const hints=questions(result,stage)
    return {...result,hints,hint:hints[0]}
  }
}

module.exports={AdaptiveHints}
