'use strict'
const assert=require('node:assert/strict')
const {run}=require('./worker')
const {search}=require('./engine')
const fixture=require('./fixture.json')
const {checkout}=require('./example')
async function smoke(){
  const python=process.argv[2]||'python'
  const execute=f=>run(f,python)
  for(const kind of ['separate','overlap','conflict']){
    const h=checkout(fixture,kind).events
    const r=await search(h,execute,()=>false,python)
    if(kind==='conflict'){
      assert.equal(r.files,undefined)
      assert.ok(r.log.some(l=>l.includes('conflict')))
    } else {
      assert.equal(r.skip.id,1); assert.ok(r.log[0].includes('#1 after #0'))
      assert.equal(r.skip.line,5)
      assert.equal(r.tests.length,3)
      assert.equal(r.files['pricing.py'],h.at(-1).files['pricing.py'].replace('subtotal > 500','subtotal >= 500'))
      assert.equal(r.files['test_checkout.py'],fixture['test_checkout.py'])
    }
    console.log(kind,r.reason)
  }
}
smoke().catch(e=>{console.error(e);process.exitCode=1})
