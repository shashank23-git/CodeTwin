'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const path = require('node:path')
const childProcess = require('node:child_process')
const fs = require('node:fs')
const {runFramework,parseReport} = require('./framework-worker')

test('only complete reports with stable names from selected suites are accepted',()=>{
  const dir = process.cwd(), names=['a/price.test.js','b/price.test.js']
  const suites = names.map(name=>({name:path.join(dir,name),status:'passed',
    assertionResults:[{fullName:'boundary',status:'passed'}]}))
  const report={success:true,numTotalTests:2,numPassedTests:2,numFailedTests:0,testResults:suites}
  const check = (r,code=0)=>parseReport({...report,...r},dir,names,code)
  assert.deepEqual(check({}).tests,names.map(name=>name+' :: boundary'))
  for (const patch of [{numPassedTests:1},{success:false},{numPendingTests:1},{numTodoTests:1},
    {testResults:suites.slice(1)},{numRuntimeErrorTestSuites:1},{wasInterrupted:true}])
    assert.throws(()=>check(patch),/Incomplete/)
  assert.throws(()=>check({},1),/Incomplete/)
  suites[0].assertionResults.push(suites[0].assertionResults[0])
  assert.throws(()=>check({}),/Duplicate/)
})

test('unsupported runner, missing dependencies and revoked approval do not run tests',async()=>{
  const data = {'fee.js':'','fee.test.js':''}
  await assert.rejects(runFramework(data,null,__dirname,'scripts'),/Jest/)
  await assert.rejects(runFramework(data,null,path.join(__dirname,'not-installed'),'jest'),/Missing local/)
  await assert.rejects(runFramework(data,{isCancellationRequested:true},__dirname,'vitest'),/Cancelled/)
})

const root=process.env.CODETWIN_TEST_PROJECT
for (const runner of ['jest','vitest']) {
  const ext = runner==='jest'?'jsx':'tsx'
  const src = 'src/cart/Price.'+ext
  const spec = 'tests/checkout/price.spec.'+ext
  const sample = {
    [src]:'export function Price({total}) { return <span>{total >= 500 ? 0 : 40}</span> }',
    [spec]:[
      runner==='vitest'?"import {test, expect} from 'vitest'":"import {test, expect} from '@jest/globals'",
      "import {renderToStaticMarkup} from 'react-dom/server'",
      "import {Price} from '../../src/cart/Price'",
      "test('delivery threshold',()=>expect(renderToStaticMarkup(<Price total={500}/>)).toBe('<span>0</span>'))"
    ].join('\n')
  }
  const run = files => runFramework(files,null,root,runner)
  test(runner+' runs nested React tests against temporary sources',{skip:!root},async t=>{
    // Keep diagnostics scoped to these test fixtures. The product never logs
    // source-level output or relies on console messages to judge success.
    const launch = childProcess.execFile
    let diagnostics = ''
    t.mock.method(childProcess,'execFile',(command,args,options,done)=>
      launch(command,args,options,(err,stdout,stderr)=>{
        diagnostics = (stderr+'\n'+stdout).slice(-2000)
        const file = path.join(options.cwd,'ct-results.json')
        if (fs.existsSync(file)) diagnostics += '\n'+fs.readFileSync(file,'utf8').slice(-2000)
        done(err,stdout,stderr)
      }))
    const tests = [spec+' :: delivery threshold']
    try {
      assert.deepEqual(await run(sample),{status:'pass',tests,failed:[]})
      const faulty = {...sample,[src]:sample[src].replace('>=','>')}
      assert.deepEqual(await run(faulty),{status:'fail',tests,failed:tests})
      await assert.rejects(run({...sample,[spec]:sample[spec]+"\ntest.skip('not run',()=>{})"}),/Incomplete/)
      await assert.rejects(run({...sample,[spec]:"throw Error('load error')"}),/Incomplete/)
    } catch (error) {
      t.diagnostic(diagnostics)
      throw error
    }
  })
}
