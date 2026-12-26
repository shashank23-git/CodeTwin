'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {safeName,isPython,checkedScope,sourcePath} = require('./source-files')
const {listFiles,Recorder} = require('./desktop-recorder')
const {prepare} = require('./apply')

function project(t) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(),'ct-nested-'))
  t.after(()=>fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3}))
  const root = path.join(tmp,'my project'), storage = path.join(tmp,'store')
  const write = (name,body) => {
    const file = path.join(root,name)
    fs.mkdirSync(path.dirname(file),{recursive:true})
    fs.writeFileSync(file,body)
  }
  const file = 'src/cart/fee.js', suite = '__tests__/fee.test.js'
  const before = {[file]:'return x > 500\r\n',[suite]:'test source'}
  const after = {...before,[file]:'return x >= 500\r\n'}
  for (const [name,text] of Object.entries(before)) write(name,text)
  return {root,storage,write,file,suite,before,after}
}

test('only canonical relative paths are accepted, including on Windows',()=>{
  for (const name of ['src/Pricing.tsx','src/ui/card.jsx','lib/util.test.js','ui-v2.1/Order.java','app/model.py'])
    assert.ok(safeName(name),name)
  for (const name of ['C:/a.ts','/a.ts','../x.js','./a.js','src//a.ts','src\\a.ts','dir/../x.ts',
    'src/.hidden.ts','src/.git/a.js','src/LPT1.ts','lib/AUX/x.jsx','src/space /x.js',
    'src/a.ts:stream','dist/app.js','lib/NODE_MODULES/a.ts','folder/'.repeat(17)+'a.ts'])
    assert.equal(safeName(name),false,name)
  assert.ok(isPython('src/util.py'))
  assert.ok(!isPython('../util.py'))
  assert.equal(checkedScope('src/Price.tsx:Fee',['src/Price.tsx']),'src/Price.tsx:Fee')
  assert.throws(()=>checkedScope('src/helper.py:$bad',['src/helper.py']))
})

test('discover source files while keeping same-name files and ignored directories separate',t=>{
  const {root,storage,write,file,suite} = project(t)
  const extras = ['src/other/fee.js','src/User.tsx','lib/panel.jsx','models/Pricing.java','test/unit.py']
  for (const name of [...extras,'dist/build.ts','src/node_modules/dep/test.js','.git/stored.js',
                       'build/generated.ts','coverage/output.jsx','src/.env','vendor/api.ts'])
    write(name,'before')
  assert.deepEqual(listFiles(root),[file,suite,...extras].sort())
  const recorder = new Recorder(root,[file, ...extras],storage)
  const session = recorder.start()
  write('src/other/fee.js','after')
  recorder.poll()
  recorder.poll()
  assert.deepEqual(session.events.at(-1).changed,['src/other/fee.js'])
  assert.equal(session.events.at(-1).files[file],'return x > 500\r\n')
  assert.throws(()=>new Recorder(root,['dist/build.ts'],storage))
  assert.throws(()=>sourcePath(root,'../outside.js'))
  recorder.stop()
})

test('nested recovery rechecks companion files, protects tests, backs up relative paths and undoes',async t=>{
  const {root,storage,write,file,suite,before,after} = project(t)
  for (const runner of ['node','jest','vitest']) {
    assert.throws(()=>prepare(root,before,{...before,[suite]:'changed'},storage,runner))
    const stale = prepare(root,before,after,storage,runner)
    write(suite,'stale')
    await assert.rejects(stale.apply(async()=>true),/changed/)
    write(suite,before[suite])
    const tx = prepare(root,before,after,storage,runner)
    await tx.apply(async()=>true)
    assert.equal(fs.readFileSync(sourcePath(root,file),'utf8'),after[file])
    assert.ok(tx.restorePoint.endsWith(path.normalize(file)))
    assert.equal(fs.readFileSync(tx.restorePoint,'utf8'),before[file])
    tx.undo()
    assert.equal(fs.readFileSync(sourcePath(root,file),'utf8'),before[file])
  }
})

test('parent junctions cannot redirect source discovery, reads, apply or undo',async t=>{
  const {root,storage,file,before,after} = project(t)
  const recorder = new Recorder(root,Object.keys(before),storage)
  const session = recorder.start()
  const tx = prepare(root,before,after,storage,'node')
  await tx.apply(async()=>true)
  const pending = prepare(root,after,before,storage,'node')
  const folder = path.join(root,'src'), other = path.join(path.dirname(root),'other')
  fs.renameSync(folder,other)
  try { fs.symlinkSync(other,folder,'junction') }
  catch (err) {
    if (!['EPERM','EACCES'].includes(err.code)) throw err
    // Some locked-down Windows accounts cannot create junctions.
    fs.mkdirSync(folder)
    const lstat=fs.lstatSync
    t.mock.method(fs,'lstatSync',(p,...args)=>p===folder?
      {isSymbolicLink:()=>true,isDirectory:()=>true}:lstat(p,...args))
  }
  assert.ok(!listFiles(root).includes(file))
  assert.throws(()=>sourcePath(root,file),/directory/)
  recorder.poll()
  assert.equal(session.state,'paused')
  await assert.rejects(pending.apply(async()=>true),/directory/)
  assert.throws(()=>tx.undo(),/directory/)
  assert.equal(fs.readFileSync(path.join(other,'cart','fee.js'),'utf8'),after[file])
})
