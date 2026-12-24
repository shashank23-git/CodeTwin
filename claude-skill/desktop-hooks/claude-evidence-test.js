'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {Recorder} = require('../../desktop-recorder')
const {Evidence} = require('./claude-evidence')

function setup(t,initial='x = 1\n') {
  const folder=fs.mkdtempSync(path.join(os.tmpdir(),'ct-evidence-'))
  t.after(()=>fs.rmSync(folder,{recursive:true,force:true,maxRetries:3}))
  const project=path.join(folder,'project')
  fs.mkdirSync(project)
  const write=(body,name='a.py')=>fs.writeFileSync(path.join(project,name),body)
  write(initial)
  write('y = 3\n','b.py')
  const r=new Recorder(project,['a.py','b.py'],path.join(folder,'history'))
  const s=r.start()
  const evidence=new Evidence(r)
  const emit=(phase,props={})=>evidence.accept({id:'private-id',phase,name:'a.py',tool:'Edit',
    input:{old_string:'1',new_string:'2',replace_all:false},...props})
  function capture() {r.poll();r.poll();return s.events.at(-1)}
  return {r,s,evidence,write,emit,capture}
}

test('fast Edit records once, persists a hashed reference and survives reload',t=>{
  const {r,s,emit,write,capture}=setup(t)
  assert.equal(emit('pre'),false)
  write('x = 2\n')
  assert.equal(emit('post'),true)
  assert.equal(emit('post'),false)
  capture()
  assert.equal(s.events.length,2)
  const point=r.history.load(s.start).events[1]
  assert.equal(point.origin,'AI · Claude')
  assert.equal(point.claude.tool,'Edit')
  assert.match(point.claude.id,/^[a-f0-9]{64}$/)
  assert.equal(/private-id|old_string|new_string/.test(JSON.stringify(point)),false)
})

test('successful Write reuses watcher checkpoint and retains canonical hook hash',t=>{
  const {s,write,capture,emit}=setup(t)
  const props={tool:'Write',id:'a'.repeat(64),input:{content:'x = 5\n'}}
  emit('pre',props)
  write(props.input.content)
  const auto=capture()
  assert.equal(emit('post',props),true)
  assert.equal(s.events.length,2)
  assert.deepEqual(auto.claude,{id:props.id,tool:'Write'})
})

test('CRLF conversion, literal replacement tokens and replace_all',t=>{
  const {s,emit,write}=setup(t,'x = 1\r\nx = 1\r\n')
  const props={input:{old_string:'1\n',new_string:'"$&"\n',replace_all:true}}
  emit('pre',props)
  write('x = "$&"\r\nx = "$&"\r\n')
  assert.equal(emit('post',props),true)
  assert.equal(s.events[1].files['a.py'],'x = "$&"\r\nx = "$&"\r\n')
})

for(const why of ['missing pre','duplicate pre','failed','cleared','stale pre','mismatch','another file',
  'manual label','manual Unknown','wrong id','wrong tool','changed arguments','untracked','overlap','gap','paused','stopped','another checkpoint']){
  test(why+' cannot attribute an edit',t=>{
    const {r,s,evidence,emit,write,capture}=setup(t)
    if(why==='stale pre')write('unexpected')
    if(why!=='missing pre')emit('pre',why==='untracked'?{name:'c.py'}:{})
    if(why==='duplicate pre')emit('pre')
    if(why==='failed')emit('failed',{input:{}})
    if(why==='cleared')evidence.clear()
    if(why==='overlap')emit('pre',{id:'different'})
    if(why==='gap'||why==='paused')r.pause()
    if(why==='gap')r.resume()
    if(why==='stopped')r.stop()
    if(why==='another checkpoint')r.manual()
    write(why==='mismatch'?'x = 22\n':'x = 2\n')
    if(why==='another file')write('y = 4\n','b.py')
    if(why==='manual label')capture().origin='Human (manual)'
    if(why==='manual Unknown')capture().manualLabel=true
    const args=why==='wrong id'?{id:'unexpected'}:
      why==='wrong tool'?{tool:'Write',input:{content:'x = 2\n'}}:
      why==='changed arguments'?{input:{old_string:'x = 1',new_string:'x = 2'}}:{}
    assert.equal(emit('post',args),false)
    capture()
    assert.equal(s.events.some(e=>e.claude||e.origin==='AI · Claude'),false)
    if(why==='manual label')assert.equal(s.events.at(-1).origin,'Human (manual)')
  })
}

test('repeated and ambiguous matches require explicit replace_all',t=>{
  const {emit,write}=setup(t,'x = 11\n')
  emit('pre')
  write('x = 21\n')
  assert.equal(emit('post'),false)
})
