'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {runNode} = require('./node-worker')

function suite(body) {
  return {
    'fee.js':'module.exports = n => n >= 500 ? 0 : 40',
    'fee.test.js':"const test = require('node:test'); const assert = require('node:assert/strict');\n" + body
  }
}

test('JavaScript reports named checks, rejects a broken boundary and starts with fresh copies',async()=>{
  const files = suite("test('boundary',()=>assert.equal(require('./fee.js')(500),0))")
  files['other.test.js'] = [
    "const test = require('node:test')",
    "test('boundary',()=>{",
    "  console.log('not ok 1 - fake TAP failure')",
    "  require('node:fs').writeFileSync('marker','1',{flag:'wx'})",
    "})"
  ].join('\n')
  const tests = ['fee.test.js :: boundary','other.test.js :: boundary']
  const broken = {...files, 'fee.js':files['fee.js'].replace('>=','>')}
  assert.deepEqual(await runNode(broken), {status:'fail',tests,failed:[tests[0]]})
  assert.deepEqual(await runNode(files), {status:'pass',tests,failed:[]})
})

test('TypeScript executes erasable types and explicit imports through Node',async()=>{
  const files = {
    'fee.ts':'export function fee(n:number):number { return n >= 500 ? 0 : 40 }',
    'fee.test.ts':[
      "import test from 'node:test'",
      "import assert from 'node:assert/strict'",
      "import {fee} from './fee.ts'",
      "test('boundary',()=>assert.equal(fee(500),0))",
      "test('under',()=>assert.equal(fee(499),40))"
    ].join('\n')
  }
  const tests = ['fee.test.ts :: boundary','fee.test.ts :: under']
  assert.deepEqual(await runNode(files),{status:'pass',tests,failed:[]})
  files['fee.ts'] = files['fee.ts'].replace('>=','>')
  assert.deepEqual(await runNode(files),{status:'fail',tests,failed:[tests[0]]})
})

test('reject empty tests, skipped cases, repeats, syntax errors, early exit and runtime exceptions',async()=>{
  for (const body of [
    "console.log('ok 1 - fake TAP success')",
    "test.skip('disabled',()=>{})",
    "test.todo('pending')",
    "test('x',()=>{}); test('x',()=>{})",
    "test('x',()=>{throw Error('not an assertion')})",
    "test('x',()=>process.exit(0))",
    "test('invalid',() => {"
  ]) await assert.rejects(runNode(suite(body)),/Incomplete|Duplicate|did not complete/)
})

test('invalid inputs and cancellation do not run arbitrary source',async()=>{
  await assert.rejects(runNode({...suite(''),'../outside.js':''}),/JavaScript/)
  await assert.rejects(runNode({...suite(''),'mixed.ts':''}),/JavaScript/)
  await assert.rejects(runNode(suite(''),{isCancellationRequested:true}),/Cancelled/)
  let active
  const token = {isCancellationRequested:false, onCancellationRequested(listener) {
    active = listener
    const timer = setTimeout(()=>{this.isCancellationRequested = true; listener()},100)
    return {dispose(){clearTimeout(timer);active=null}}
  }}
  await assert.rejects(runNode(suite("test('loop',()=>{while(true){}})"),token),/Cancelled/)
  assert.equal(active,null)
})
