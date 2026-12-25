'use strict'
const {execFileSync} = require('node:child_process')
const path = require('node:path')
const core = require('./core')
const {checkedScope} = require('./source-files')
const {reviewSource} = require('./source-scope')

function scopeReport(before,after,value,python,timeout=15000){
  const names=Object.keys(after)
  const scope=checkedScope(value,names)
  const allowed=scope.split(':')[0]
  const lines=[scope?'Scope · '+scope:'Scope unspecified']
  const changed=names.filter(n=>before[n]!==after[n])
  if(!changed.length)return {lines:[...lines,'No edits between these checkpoints.']}
  // Partition by language before analysis. Never feed JS, TS or Java to ast.parse.
  const pick=(point,py)=>Object.fromEntries(names.filter(n=>core.safeName(n)===py).map(n=>[n,point[n]]))
  const pyChanges=changed.filter(core.safeName)
  if(pyChanges.length){
    const external=scope&&!core.safeName(allowed)
    if(external)for(const name of pyChanges)lines.push('Changed · '+name+' · Outside scope')
    const input={before:pick(before,true),after:pick(after,true),scope:external?'':scope}
    const result=JSON.parse(execFileSync(python,['-I','-B',path.join(__dirname,'scope_review.py')],{
      input:JSON.stringify(input),encoding:'utf8',timeout,windowsHide:true}))
    lines.push(...result.lines.slice(1))
  }
  if(changed.length>pyChanges.length){
    lines.push(...reviewSource(pick(before,false),pick(after,false),scope).lines)
  }
  return {lines}
}

module.exports = {scopeReport}
