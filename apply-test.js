'use strict'
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const assert = require('node:assert/strict')
const {test} = require('node:test')
const {prepare} = require('./apply')

function setup(t) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-apply-'))
  t.after(() => fs.rmSync(tmp, {recursive:true, force:true}))
  const root = path.join(tmp,'project'), storage = path.join(tmp,'local')
  fs.mkdirSync(root)
  const files = {'price.py':'x = 10\r\n','tax.py':'tax = 2\n','test_price.py':'assert True\n'}
  const candidate = {...files,'price.py':'x = 11\r\n'}
  for (const [file, content] of Object.entries(files)) fs.writeFileSync(path.join(root,file), content)
  const target = path.join(root,'price.py')
  return {root, storage, target, files, candidate, read:()=>fs.readFileSync(target,'utf8'),
    make:(next=candidate,where=storage)=>prepare(root,files,next,where)}
}

test('approved patch, persistent snapshot and exact one-shot undo', async t => {
  const s = setup(t), tx = s.make()
  assert.equal(tx.name, 'price.py')
  assert.equal(s.read(),s.files[tx.name])
  assert.equal(await tx.apply(async () => {
    assert.equal(s.read(),s.candidate[tx.name])
    assert.equal(fs.readFileSync(tx.restorePoint,'utf8'),s.files[tx.name])
    assert.throws(()=>tx.undo())
    return true
  }),true)
  assert.equal(tx.undo(),true)
  assert.equal(s.read(),s.files[tx.name])
  assert.throws(()=>tx.undo())
  await assert.rejects(tx.apply(async()=>true))
})

test('refuse altered protected tests, multiple changes, added files and unsafe storage', t => {
  const s = setup(t)
  assert.throws(()=>s.make({...s.files,'test_price.py':'pass'}))
  assert.throws(()=>s.make({...s.candidate,'tax.py':'pass'}))
  assert.throws(()=>s.make({...s.candidate,'new.py':'pass'}))
  assert.throws(()=>s.make(s.candidate,s.root))
  assert.equal(s.read(),s.files['price.py'])
})

test('stale companion file invalidates the preview', async t => {
  const s = setup(t), tx = s.make()
  fs.writeFileSync(path.join(s.root,'tax.py'),'changed')
  await assert.rejects(tx.apply(async()=>true),/changed/)
  assert.equal(s.read(),s.files['price.py'])
})

test('false or throwing verifier rolls back', async t => {
  const s = setup(t)
  for (const verify of [async()=>false, async()=>{throw Error('runner stopped')}]) {
    await assert.rejects(s.make().apply(verify),/Original restored/)
    assert.equal(s.read(),s.files['price.py'])
  }
})

test('a later user change blocks undo', async t => {
  const s = setup(t), tx = s.make()
  await tx.apply(async()=>true)
  fs.writeFileSync(s.target,'later')
  assert.throws(()=>tx.undo(),/changed/)
  assert.equal(s.read(),'later')
})

test('preserve overlapping work during a failed verification and identify backup', async t => {
  const s = setup(t), tx = s.make()
  await assert.rejects(tx.apply(async()=>{
    fs.writeFileSync(s.target,'later')
    return false
  }),err=>err.message.includes(tx.restorePoint))
  assert.equal(s.read(),'later')
  assert.equal(fs.readFileSync(tx.restorePoint,'utf8'),s.files[tx.name])
})

test('refuse redirected storage', async t => {
  const s = setup(t), tx = s.make()
  try {
    fs.symlinkSync(s.root,s.storage,'junction')
  } catch (err) {
    if (err.code !== 'EPERM') throw err
    t.diagnostic('Junction creation denied. Supplying a symlink stat for the storage directory.')
    fs.mkdirSync(s.storage)
    const original = fs.lstatSync
    t.mock.method(fs, 'lstatSync', (file, ...args) => file === s.storage
      ? {isSymbolicLink:()=>true,isDirectory:()=>true}
      : original(file,...args))
  }
  await assert.rejects(tx.apply(async()=>true),/Unsafe directory/)
  assert.equal(s.read(),s.files['price.py'])
})

test('failed write leaves original untouched', async t => {
  const s = setup(t), tx = s.make()
  fs.chmodSync(s.target,0o444)
  try {
    await assert.rejects(tx.apply(async()=>true),/Read-only/)
    assert.equal(s.read(),s.files['price.py'])
  } finally {
    fs.chmodSync(s.target,0o600)
  }
})
