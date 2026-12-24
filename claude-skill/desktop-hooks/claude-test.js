'use strict'
// Execute the generated hooks against an actual desktop process. Claude events
// are fixtures. No Claude authentication, project configuration or network needed.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {spawn, spawnSync} = require('node:child_process')
const {setTimeout: delay} = require('node:timers/promises')
const fixture = require('../../fixture.json')
const rootPath = path.resolve(__dirname, '../..')

function desktop(storage) {
  const child = spawn(process.execPath, [path.join(rootPath,'desktop-backend.js')], {
    windowsHide:true, cwd:rootPath, env:{...process.env, CODETWIN_DESKTOP_DATA:storage,
      CODETWIN_PYTHON:process.env.CODETWIN_PYTHON || (process.platform==='win32'?'python':'python3')}
  })
  const lines = readline.createInterface({input:child.stdout,crlfDelay:Infinity})
  const replies = lines[Symbol.asyncIterator]()
  const closed = new Promise(resolve=>child.once('close',resolve))
  let serial = 0, errors = ''
  child.stderr.on('data', chunk=>{errors=(errors+chunk).slice(-2048)})
  child.stdin.on('error', e=>{errors+=e.message})
  async function send(op, params={}, ok=true) {
    const id = ++serial
    child.stdin.write(JSON.stringify({op,id,...params})+'\n')
    const timer = setTimeout(()=>child.kill(),30000)
    try {
      const reply = await replies.next()
      assert.ok(!reply.done,'Backend exited during '+op+' '+errors)
      const r = JSON.parse(reply.value)
      assert.equal(r.id,id)
      assert.equal(r.ok,ok,op+' '+(r.error||'unexpected success'))
      return r.data
    } finally { clearTimeout(timer) }
  }
  async function close() {
    child.stdin.end()
    const timer = setTimeout(()=>child.kill(),3000)
    try { await closed } finally { clearTimeout(timer); lines.close() }
  }
  return {send,close}
}

function invoke(settings, root, phase, input, id) {
  const event = {hook_event_name:phase, session_id:'private-session-320a',
    transcript_path:path.join(root,'private-transcript-30fd.jsonl'), cwd:root,
    permission_mode:'default', tool_name:'Edit', tool_use_id:id, tool_input:input,
    prompt:'private-prompt-9588'}
  if(phase==='PostToolUse')event.tool_response={filePath:input.file_path,type:'update'}
  if(phase==='PostToolUseFailure')event.error='private-error-106a'
  const rows = settings.hooks[phase].filter(r=>new RegExp(r.matcher).test(event.tool_name))
  assert.equal(rows.length,1,phase)
  const [hook] = rows[0].hooks
  assert.equal(hook.type,'command')
  assert.ok(path.isAbsolute(hook.command))
  assert.ok(Array.isArray(hook.args))
  const run = spawnSync(hook.command,hook.args,{input:JSON.stringify(event),cwd:root,
    windowsHide:true,timeout:10000,encoding:'utf8',env:{...process.env,CLAUDE_PROJECT_DIR:root}})
  assert.ifError(run.error)
  assert.equal(run.status,0,phase+' '+run.stderr)
  assert.equal(run.stdout.trim(),'','Hook should not affect Claude tool decisions')
}

async function observed(send,count,origin) {
  const deadline=Date.now()+15000
  while(Date.now()<deadline) {
    const s=await send('state')
    if(s.events.length===count && s.events.at(-1).origin===origin)return s.events.at(-1)
    await delay(150)
  }
  const state=await send('state')
  assert.fail('Expected '+count+' checkpoints ending in '+origin+', saw '+JSON.stringify(state.events))
}

function checkPrivacy(folder) {
  for(const item of fs.readdirSync(folder,{withFileTypes:true})) {
    const p=path.join(folder,item.name)
    if(item.isDirectory())checkPrivacy(p)
    if(item.isFile())assert.doesNotMatch(fs.readFileSync(p,'utf8'),
      /private-(?:prompt|session|transcript|error)-|toolu_private_|"old_string"|"tool_input"/)
  }
}

async function test(){
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'ct-hooks-'))
  const root=path.join(temp,'checkout example'),storage=path.join(temp,'desktop data')
  const config=path.join(root,'.claude','settings.json')
  const original='{"env":{"KEEP_ME":"untouched"}}\n'
  const pricing=path.join(root,'pricing.py')
  const request={approved:true,scope:'pricing.py:coupon_discount'}
  const id='toolu_private_001'
  const edit={file_path:pricing,old_string:'subtotal >= 500',new_string:'subtotal > 500',replace_all:false}
  const after=fixture['pricing.py'].replace(edit.old_string,edit.new_string)
  let client
  try {
    fs.mkdirSync(path.dirname(config),{recursive:true})
    fs.mkdirSync(storage)
    fs.writeFileSync(config,original)
    for(const [name,content] of Object.entries(fixture))fs.writeFileSync(path.join(root,name),content)
    client=desktop(storage)
    const {send}=client
    const initial=await send('start',{root,names:Object.keys(fixture)})
    await send('claudeConnect',{...request,approved:false},false)
    assert.equal((await send('state')).claudeLinked,false)
    const {settings}=await send('claudeConnect',request)
    assert.ok(path.isAbsolute(settings))
    assert.ok(path.relative(root,settings).startsWith('..'+path.sep))
    assert.equal((await send('state')).claudeLinked,true)
    const hooks=JSON.parse(fs.readFileSync(settings,'utf8'))
    const hook=(phase,event=edit,key=id)=>invoke(hooks,root,phase,event,key)
    hook('PreToolUse')
    fs.writeFileSync(pricing,after)
    hook('PostToolUse')
    const changed=await observed(send,2,'AI · Claude')
    assert.deepEqual(changed.changed,['pricing.py'])
    assert.equal(changed.claude.tool,'Edit')
    assert.match(changed.claude.id,/^[a-f0-9]{64}$/i)
    assert.ok(changed.claude.lines.some(s=>s.includes('Outside scope')&&s.includes('delivery_fee')))
    const reverse={...edit,old_string:edit.new_string,new_string:edit.old_string}
    hook('PreToolUse',reverse,'toolu_private_002')
    hook('PostToolUseFailure',reverse,'toolu_private_002')
    fs.writeFileSync(pricing,fixture['pricing.py'])
    const external=await observed(send,3,'Unknown')
    assert.ok(!external.claude)
    checkPrivacy(storage)
    await send('pause')
    assert.equal((await send('state')).claudeLinked,false)
    assert.ok(!fs.existsSync(settings))
    hook('PreToolUse')
    fs.writeFileSync(pricing,after)
    hook('PostToolUse')
    assert.equal((await send('state')).events.length,3)
    await send('resume')
    assert.equal((await send('state')).claudeLinked,false)
    hook('PreToolUse',reverse,'toolu_private_003')
    fs.writeFileSync(pricing,fixture['pricing.py'])
    hook('PostToolUse',reverse,'toolu_private_003')
    await observed(send,5,'Unknown')
    const fresh=await send('claudeConnect',request)
    await send('claudeDisconnect')
    assert.equal((await send('state')).claudeLinked,false)
    assert.ok(!fs.existsSync(fresh.settings))
    await send('stop')
    const reopened=await send('open',{root,start:initial.start})
    assert.deepEqual(reopened.events[1].claude,changed.claude)
    assert.equal(reopened.claudeLinked,false)
    assert.equal(fs.readFileSync(config,'utf8'),original)
    assert.deepEqual(fs.readdirSync(path.dirname(config)),['settings.json'])
    checkPrivacy(storage)
    console.log('Claude hook integration passed: consent, attribution, scope, failure, pause, stale hooks, privacy, persistence and cleanup.')
  } finally {
    if(client)await client.close()
    fs.rmSync(temp,{recursive:true,force:true,maxRetries:3})
  }
}
test().catch(err=>{console.error(err);process.exitCode=1})
