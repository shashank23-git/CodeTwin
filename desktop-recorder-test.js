'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const {Recorder,listFiles} = require('./desktop-recorder')
const {History} = require('./history')
const {validate} = require('./engine')

function setup(t) {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(),'ct-rec-'))
  t.after(()=>fs.rmSync(temp,{recursive:true,force:true}))
  const root = path.join(temp,'project')
  const storage = path.join(temp,'history')
  fs.mkdirSync(root)
  const write = (name,text)=>fs.writeFileSync(path.join(root,name),text)
  write('app.py','n = 1\r\n')
  write('test_app.py','pass\n')
  const recorder = new Recorder(root,['app.py','test_app.py'],storage)
  return {root,storage,recorder,write}
}

test('stable saves are ordered, preserved byte for byte and persisted',t=>{
  const {recorder:r,write,storage}=setup(t)
  const s=r.start()
  assert.equal(r.read()['app.py'],'n = 1\r\n')
  write('app.py','n = ')
  assert.equal(r.poll(),undefined)
  write('app.py','n = 2\r\n')
  assert.equal(r.poll(),undefined)
  const changed=r.poll()
  assert.deepEqual(changed.changed,['app.py'])
  assert.equal(changed.origin,'Unknown')
  assert.equal(changed.files['app.py'],'n = 2\r\n')
  assert.equal(r.poll(),undefined)
  write('app.py','transient')
  r.poll()
  write('app.py','n = 2\r\n')
  r.poll()
  assert.equal(s.events.length,2)
  assert.equal(r.manual().id,2)
  const stored=new History(storage)
  assert.equal(stored.load(s.start).interrupted,true)
  write('app.py','last')
  r.stop()
  assert.equal(s.events.at(-1).files['app.py'],'last')
  assert.deepEqual(stored.load(s.start),s)
})

test('an editor save during a read discards the sample and waits for two fresh polls', t=>{
  const {recorder:r,write}=setup(t)
  const session=r.start()
  write('app.py','draft')
  r.poll()
  const read=fs.readSync
  let interrupted=false
  t.mock.method(fs,'readSync',(...args)=>{
    const n=read(...args)
    if (n && !interrupted) {
      interrupted=true
      write('app.py','final version')
    }
    return n
  })
  r.poll()
  assert.ok(interrupted)
  assert.equal(session.state,'recording',r.error)
  assert.ok(r.pending,'live review must wait for a stable checkpoint')
  assert.equal(r.poll(),undefined)
  assert.equal(session.events.length,1)
  const event=r.poll()
  assert.equal(event.files['app.py'],'final version')
  assert.equal(session.events.length,2)
  assert.equal(r.pending,undefined)
})

test('repeated changes during reads pause without persisting partial content',t=>{
  const {recorder:r,write}=setup(t)
  const session=r.start()
  const stat=fs.fstatSync
  let calls=0
  t.mock.method(fs,'fstatSync',(...args)=>{
    if (args[1]?.bigint) write('app.py','x'.repeat(++calls))
    return stat(...args)
  })
  r.poll()
  assert.equal(session.state,'recording')
  r.poll()
  assert.equal(session.state,'paused')
  assert.match(r.error,/changed while opening/)
  assert.equal(session.events.length,1)
  assert.equal(r.pending,undefined)
})

test('pause flushes a recent save and resume never backfills a gap', t=>{
  const {recorder:r,write}=setup(t)
  const s=r.start()
  write('app.py','before')
  r.poll()
  r.pause()
  assert.equal(s.events.at(-1).files['app.py'],'before')
  write('app.py','private')
  r.poll(); r.poll()
  assert.throws(()=>r.manual())
  write('app.py','resume')
  r.resume()
  assert.equal(s.events.length,3)
  assert.equal(s.events.at(-1).segment,1)
  assert.deepEqual(s.events.at(-1).changed,[])
  assert.throws(()=>validate(s.events),/gap/)
  assert.ok(!JSON.stringify(s).includes('private'))
  r.pause()
  write('app.py','hidden')
  r.stop()
  assert.equal(s.events.length,3)
})

test('read errors pause immediately without overwriting earlier snapshots',t=>{
  const {root,recorder:r,write}=setup(t)
  const s=r.start()
  fs.unlinkSync(path.join(root,'app.py'))
  assert.doesNotThrow(()=>r.poll())
  assert.equal(s.state,'paused')
  assert.ok(r.error)
  assert.throws(()=>r.resume())
  write('app.py',Buffer.from([0xff]))
  assert.throws(()=>r.resume(),/UTF-8/)
  write('app.py','\ufeffresumed\r\n')
  r.resume()
  assert.equal(s.events.length,2)
  assert.equal(s.events[1].files['app.py'],'\ufeffresumed\r\n')
  assert.equal(r.error,'')
  write('app.py','\0')
  r.poll()
  assert.equal(s.state,'paused')
})

test('allowlist, safe directories and size boundaries',t=>{
  const {root,storage,write}=setup(t)
  for(const name of ['.env','__init__.py','test.txt','private.pem']) write(name,'secret')
  fs.mkdirSync(path.join(root,'folder.py'))
  assert.deepEqual(listFiles(root),['app.py','test_app.py'])
  for(const names of [[],['../x.py'],['.env'],['app.py','App.py']])
    assert.throws(()=>new Recorder(root,names,storage))
  assert.throws(()=>new Recorder(root,['app.py'],path.join(root,'logs')))
  write('app.py','a'.repeat(131073))
  assert.ok(!listFiles(root).includes('app.py'))
  assert.throws(()=>new Recorder(root,['app.py'],storage).start(),/128 KiB/)
  write('app.py','a'.repeat(131072))
  write('test_app.py','b'.repeat(131072))
  write('extra.py','c')
  assert.throws(()=>new Recorder(root,listFiles(root),storage).start(),/256 KiB/)
  new Recorder(root,['app.py','test_app.py'],storage).start()
})

test('links are excluded and cannot replace selected sources',t=>{
  const {root,recorder:r}=setup(t)
  const file=path.join(root,'app.py')
  const target=path.join(root,'test_app.py')
  r.start()
  fs.unlinkSync(file)
  try {fs.symlinkSync(target,file)}
  catch(err){
    if(!['EPERM','EACCES'].includes(err.code))throw err
    t.diagnostic('Symlink creation denied. Simulating a symlink metadata response.')
    fs.writeFileSync(file,'unreadable')
    const lstat=fs.lstatSync
    t.mock.method(fs,'lstatSync',(p,...args)=>p===file?
      {isFile:()=>false,isSymbolicLink:()=>true}:lstat(p,...args))
  }
  assert.ok(!listFiles(root).includes('app.py'))
  r.poll()
  assert.equal(r.session.state,'paused')
})

test('recording stops at 120 checkpoints, including baseline',t=>{
  const {recorder:r}=setup(t)
  const s=r.start()
  for(let i=1;i<120;i++)r.manual()
  assert.equal(s.events.length,120)
  assert.equal(s.state,'stopped')
  assert.throws(()=>r.manual())
  assert.equal(r.poll(),undefined)
})
