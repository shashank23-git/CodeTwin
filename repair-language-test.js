'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {begin,capture} = require('./core')
const {recoveryFor} = require('./recovery-support')
const {previewRepair} = require('./repair')

async function check(language) {
  assert.ok(['js','ts','java'].includes(language),'Choose js, ts or java')
  const java = language==='java'
  const source = java ? 'Pricing.java' : 'pricing.'+language
  const test = java ? 'PricingTest.java' : 'pricing.test.'+language
  const root = path.join(__dirname,language+'-demo')
  const read = name => fs.readFileSync(path.join(root,name),'utf8')
  const original = {[source]:read(source), [test]:read(test)}
  const session = begin(original,1000)

  // One save breaks free delivery at 500 and changes the test to expect a fee.
  const assertion = java ? 'delivery(500, false) == ' : 'delivery(500, false), '
  const latest = {
    [source]:original[source].replace('>= 500','> 500'),
    [test]:original[test].replace(assertion+'0',assertion+'40')
  }
  const edit = capture(session,latest,'Saved change',2000)
  assert.deepEqual(edit.changed,[source,test])
  const snapshot = JSON.stringify(session.events)
  const token = {isCancellationRequested:false,onCancellationRequested:()=>({dispose(){}})}
  const python = process.env.CODETWIN_PYTHON || (process.platform==='win32'?'python':'python3')
  const {execute,strategy} = recoveryFor(latest,python,root,session)
  const result = await previewRepair(session.events,execute,token,python,strategy)
  assert.equal(result.verified,false,result.reason)
  assert.ok(Array.isArray(result.conflicts) && result.conflicts.length>0,result.reason)
  assert.deepEqual(result.files,{[source]:original[source],[test]:latest[test]})
  assert.equal(JSON.stringify(session.events),snapshot)
  console.log(language+' repair preserved the current test and reported its conflict.')
}

async function main() {
  const requested = process.argv.slice(2)
  for (const language of requested.length ? requested : ['js','ts','java']) await check(language)
}
main().catch(error=>{ console.error(error); process.exitCode=1 })
