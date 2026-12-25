import {execFile} from 'node:child_process'
import {join} from 'node:path'
import {safeName,isTest} from './core'
type Files = Record<string,string>
interface Point {id:number; segment:number; origin:string; files:Files}
interface Result {status:string; tests:string[]; failed:string[]; message?:string}
interface Omission {name:string; id:number; line:number; function:string; before:string; after:string}
interface Candidate {skip:Omission; text?:string; conflict?:string}
interface Verdict {log:string[]; reason:string; files?:Files; skip?:Omission; tests?:string[]}

export function validate(h:Point[]) {
  if(h.length<2)throw Error('Save at least one change after the baseline.')
  const names=Object.keys(h[0].files).sort()
  if(!names.every(safeName)||!names.some(isTest)||names.every(isTest))
    throw Error('Select Python modules and test_*.py files.')
  for(const [i,e] of h.entries()){
    if(e.id!==h[0].id+i || e.segment!==h[0].segment)throw Error('Recording gap. Choose another baseline.')
    if(names.join('|')!==Object.keys(e.files).sort().join('|'))throw Error('Tracked files changed.')
    if(names.some(n=>isTest(n)&&e.files[n]!==h[0].files[n]))throw Error('Tests changed. Choose a new baseline.')
  }
}
function plan(history:Point[],end:number,python:string):Promise<Candidate[]> {
  return new Promise((resolve,reject)=>{
    const child=execFile(python,['-I','-B',join(__dirname,'bridge.py')],
      {windowsHide:true,timeout:30000,maxBuffer:16*1024*1024},(err,out)=>{
        if(err)return reject(Error('Could not run the Python replay engine. Check the selected interpreter.'))
        try {
          const r=JSON.parse(out)
          if(r.error)throw Error(r.error)
          resolve(r.options)
        } catch(e){reject(e)}
      })
    child.stdin?.on('error',reject)
    child.stdin?.end(JSON.stringify({history,end}))
  })
}
const ids=(values:string[])=>JSON.stringify([...values].sort())
export async function search(h:Point[],run:(f:Files)=>Promise<Result>,cancelled=()=>false,python='python', strategy:{validate:(h:Point[])=>void,plan:(h:Point[],end:number,python:string)=>Candidate[]|Promise<Candidate[]>}={validate,plan}):Promise<Verdict> {
  strategy.validate(h)
  const log:string[]=[]
  function guard(){if(cancelled())throw Error('Cancelled')}
  const check=async(files:Files)=>{
    guard()
    const r=await run({...files})
    guard()
    if(!r || !['pass','fail'].includes(r.status) || !r.tests?.length || !Array.isArray(r.failed) ||
        (r.status==='pass')!==(!r.failed.length) || r.failed.some(id=>!r.tests.includes(id)))
      throw Error('Test run incomplete. '+(r?.message||'Check test setup.'))
    return r
  }
  const live=h[h.length-1].files
  const current=await check(live)
  if(current.status==='pass')return {log,reason:'All checks already pass.'}
  const same=(r:Result)=>ids(r.tests)===ids(current.tests)
  const matches=(a:Result,b:Result)=>same(b)&&ids(a.failed)===ids(b.failed)
  if(!matches(current,await check(live)))return {log,reason:'Inconsistent failures. No recovery.'}
  const base=await check(h[0].files)
  if(!same(base)||!matches(base,await check(h[0].files)))return {log,reason:'Baseline is unstable or has different tests.'}
  const regressions=current.failed.filter(t=>!base.failed.includes(t))
  if(!regressions.length)return {log,reason:'No comparable earlier pass for the failure.'}
  let end=h.length-1
  for(let i=1;i<end;i++){
    const r=await check(h[i].files)
    if(!same(r))return {log,reason:'Test identities changed during replay.'}
    if(regressions.some(t=>r.failed.includes(t))){
      if(!matches(r,await check(h[i].files)))return {log,reason:'Unstable intermediate checkpoint.'}
      end=i;break
    }
  }
  log.push('First observed regression at #'+h[end].id+' after #'+h[end-1].id)
  const options=await strategy.plan(h,end,python)
  let best:Verdict|undefined,minimum=Infinity
  for(const {skip,text,conflict} of options){
    guard()
    const label='#'+skip.id+' · '+skip.name+':'+(skip.line+1)+' · '+skip.function
    if(text===undefined){log.push(label+' — conflict: '+conflict);continue}
    if(text===live[skip.name]){log.push(label+' — no effect');continue}
    const files={...live,[skip.name]:text}
    let ok=true
    for(let n=1;n<=2;n++){
      const r=await check(files)
      if(!same(r)||r.status!=='pass'){log.push(label+' — rejected on run '+n);ok=false;break}
    }
    if(ok){
      log.push(label+' — passed twice')
      const lines=live[skip.name].split('\n')
      const cost=text.split('\n').filter((line,i)=>line!==lines[i]).length
      if(cost<minimum){
        minimum=cost
        best={log,skip,files,tests:current.tests,reason:'Verified against '+current.tests.length+' checks, twice.'}
      }
    }
  }
  guard()
  return best??{log,reason:'No verified recovery among '+options.length+' alternatives.'}
}
