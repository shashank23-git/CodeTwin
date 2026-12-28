const assert=require('node:assert/strict')
const fs=require('node:fs'),os=require('node:os'),path=require('node:path')
const C=require('./core'), {History}=require('./history'),{validate,search}=require('./engine')
const {checkout}=require('./example'),fixture=require('./fixture.json')
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ct-check-'))
async function main(){
 // A file saved as UTF-8 with BOM is valid Python, including line 1.
 const marked={'student.py':'\uFEFFdef second_largest(nums):\r\n    return max(nums)\r\n'}
 for(const mode of ['auto','second_largest']){
   const feedback=await require('./worker').run(marked,process.env.CODETWIN_PYTHON||'python',undefined,mode)
   assert.equal(feedback.passed,false,feedback.message)
   assert.ok(feedback.trace.some(step=>step.startsWith('line 2 ')))
 }
 assert.equal(marked['student.py'].charCodeAt(0),0xFEFF)
 const store=new History(root)
 const m=60000,t=1700000000000
 const s=C.begin(fixture,t)
 C.activity(s,t+8*m)
 C.pause(s,t+9*m)
 assert.equal(C.capture(s,fixture,'ignored',t+10*m,true),undefined)
 C.resume(s,fixture,t+11*m)
 C.stop(s,t+15*m)
 assert.deepEqual(C.times(s),{elapsed:15*m,idle:3*m,paused:2*m,active:10*m})
 assert.throws(()=>validate(s.events),/gap/)
 assert.equal(C.safeName('../x.py'),false)
 store.save(s)
 assert.deepEqual(new History(root).load(t),s)
 const raw=C.begin(fixture)
 store.save(raw)
 const copy=store.load(raw.start)
 assert.equal(copy.state,'stopped')
 assert.equal(copy.interrupted,true)
 assert.equal(store.list().length,2)
 store.delete(t)
 assert.deepEqual(store.list(),[raw.start])
 const h=checkout(fixture).events
 const bad=structuredClone(h)
 bad[1].files['test_checkout.py']+=' '
 assert.throws(()=>validate(bad),/Tests changed/)
 assert.throws(()=>validate([h[0],h[2]]),/gap/)
 const pass={tests:['x'],failed:[],status:'pass'},fail={...pass,failed:['x'],status:'fail'}
 await assert.rejects(search(h,async()=>fail,()=>true),/Cancelled/)
 await assert.rejects(search(h,async()=>({status:'incomplete'})),/incomplete/)
 assert.match((await search(h,async()=>fail)).reason,/earlier pass/)
 let i=0
 assert.match((await search(h,async()=>++i===1?fail:pass)).reason,/Inconsistent/)
 assert.match((await search(h,async()=>pass)).reason,/already pass/)
 // Automated reviews have no interactive terminal. A student's input()
 // should receive EOF without consuming the whole Python worker timeout.
 const listeners=new Set()
 const token={onCancellationRequested(fn){listeners.add(fn);return {dispose:()=>listeners.delete(fn)}}}
 const timer=setTimeout(()=>{for(const cancel of listeners)cancel()},8000)
 try {
   const code='def two_sum(nums,target):\n    return input()'
   const report=await require('./worker').run({'student.py':code},process.env.CODETWIN_PYTHON||'python',token,'auto')
   assert.equal(report.actual,'EOFError',report.message)
   assert.equal(listeners.size,0)
 } finally {clearTimeout(timer)}
 const before=JSON.stringify(h)
 const copyh=structuredClone(h)
 for(const e of copyh)for(const name in e.files)e.files[name]=e.files[name].replaceAll('\n','\r\n')
 const r=await search(copyh,async files=>files['pricing.py'].includes('>= 500')?pass:fail)
 assert.ok(r.files['pricing.py'].includes('member or free else 40\r\n'))
 assert.equal(before,JSON.stringify(h))
 console.log('Clock, privacy, saved sessions, replay guards and CRLF checks passed')
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{fs.rmSync(root,{recursive:true,force:true})})
