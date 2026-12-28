// Simulated VS Code API only. The editor uses real disk snapshots, the Python engine and real tests.
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),assert=require('node:assert/strict')
const fixture=require('./fixture.json')
const project=fs.mkdtempSync(path.join(os.tmpdir(),'codetwin-editor-'))
const root=path.join(project,'workspace'),storage=path.join(project,'storage')
fs.mkdirSync(root)
const filename=path.join(root,'pricing.py')
for(const [name,body] of Object.entries(fixture))fs.writeFileSync(path.join(root,name),body)
const uri={scheme:'file',fsPath:filename},commands={},diffs=[],errors=[],logs=[],subscriptions=[]
let save,view,provider,approve=true
class Item{constructor(label){this.label=label}fire(){}}
const editor={
  TreeItem:Item,ThemeIcon:Item,EventEmitter:Item,Uri:{parse:u=>u},
  StatusBarAlignment:{Left:0},ProgressLocation:{Notification:1},
  commands:{
    registerCommand:(k,f)=>{commands[k]=f},
    executeCommand:async(k,...args)=>{if(k==='vscode.diff')diffs.push(args.slice(0,2).map(u=>provider.provideTextDocumentContent(u)))}
  },
  window:{
    createStatusBarItem:()=>({show(){}}),createOutputChannel:()=>({appendLine:l=>logs.push(l),clear(){},show(){}}),
    onDidChangeTextEditorSelection(){},registerTreeDataProvider:(k,v)=>{view=v},
    showInformationMessage:async(s,opt,yes)=>yes,showErrorMessage:e=>errors.push(e),
    showWarningMessage:async(s,opt,yes)=>approve?yes:undefined,
    showInputBox:async()=>'pricing.py:coupon_discount',showQuickPick:async(items,opt)=>opt?.canPickMany?items:typeof items[0]==='string'?items[0]:items.at(-1),
    withProgress:async(opt,fn)=>fn({report(){}},{isCancellationRequested:false,onCancellationRequested:()=>({dispose(){}})})
  },
  workspace:{
    workspaceFolders:[{uri:{scheme:'file',fsPath:root}}],isTrusted:true,textDocuments:[],
    getConfiguration:()=>({get:()=>process.argv[2]||'python'}),
    registerTextDocumentContentProvider:(k,v)=>{provider=v},onDidSaveTextDocument:fn=>{save=fn},
    onDidChangeTextDocument(){},onDidCloseTextDocument(){}
  }
}
const Module=require('node:module'),prior=Module._load
Module._load=function(id,...args){return id==='vscode'?editor:prior.call(this,id,...args)}
const {activate}=require('./extension')
Module._load=prior
const init=()=>activate({subscriptions,storageUri:{fsPath:storage},extension:{packageJSON:require('./package.json')}})
const cmd=async k=>{await commands['codetwin.'+k]();assert.deepEqual(errors,[])}
const dispose=()=>{for(const s of subscriptions.splice(0))s?.dispose?.()}
async function exerciseHints(){
  const doc={uri,getText:()=>'def two_sum(nums, target):\n    return [0, 0]\n',version:1,isClosed:false}
  editor.window.activeTextEditor={document:doc}
  async function review(choice,change=false){
    logs.length=0
    const prompts=[]
    editor.window.showInformationMessage=async(text,...actions)=>{
      prompts.push({text,actions})
      if(prompts.length===2&&change)doc.version++
      return prompts.length===2?choice:actions[0]
    }
    await cmd('exercise')
    assert.deepEqual(prompts[0].actions,['Give me a hint'])
    assert.deepEqual(prompts[1].actions,['Next hint','Show trace'])
    return prompts
  }
  const prompts=await review('Next hint')
  assert.equal(prompts.length,3)
  assert.deepEqual(prompts[2].actions,['Show trace'])
  assert.ok(prompts[2].text&&prompts[2].text!==prompts[1].text)
  assert.deepEqual(logs.slice(0,3),prompts.map(p=>p.text))
  assert.ok(logs.some(l=>l.startsWith('return 2 ')))
  assert.equal((await review('Show trace')).length,2)
  assert.ok(!logs.includes(prompts[2].text))
  assert.ok(logs.some(l=>l.startsWith('return 2 ')))
  assert.equal((await review(undefined)).length,2)
  assert.equal(logs.length,2,'dismissing the hint must stop coaching')
  assert.equal((await review('Next hint',true)).length,2)
  assert.equal(logs.length,2,'editing invalidates the remaining hint and trace')
}
async function exercise(){
  init()
  await cmd('start')
  const h=require('./example').checkout(fixture,'overlap').events
  for(const e of h.slice(1)){
    fs.writeFileSync(filename,e.files['pricing.py'])
    save({uri})
  }
  assert.equal(view.getChildren().filter(r=>r.label.startsWith('#')).length,3)
  await cmd('scope')
  assert.ok(logs.some(l=>l.toLowerCase().includes('outside')))
  await cmd('check')
  await cmd('incidents')
  assert.ok(logs.some(l=>l.includes('1 total')))
  await cmd('preview')
  await cmd('apply')
  assert.ok(fs.readFileSync(filename,'utf8').includes('member or subtotal >= 500'))
  await cmd('undo')
  assert.equal(fs.readFileSync(filename,'utf8'),h[2].files['pricing.py'])
  diffs.length=0
  await cmd('stop')
  dispose()
  init()
  await cmd('history')
  await cmd('compare')
  assert.equal(diffs.length,1)
  approve=false
  await cmd('preview')
  assert.equal(diffs.length,1)
  approve=true
  await cmd('preview')
  assert.equal(diffs.length,2)
  assert.ok(diffs[1][1].includes('member or subtotal >= 500'))
  assert.ok(logs.some(l=>l.includes('First observed regression at #1')))
  assert.equal(fs.readFileSync(filename,'utf8'),h[2].files['pricing.py'])
  await cmd('start')
  await cmd('toggle')
  fs.writeFileSync(filename,fixture['pricing.py'])
  save({uri})
  await cmd('toggle')
  assert.equal(view.getChildren().filter(r=>r.label.startsWith('#')).length,2)
  await cmd('stop')
  await exerciseHints()
  console.log('Passed: exercise hints and traces, local saves, reopen, compare, denied run, approved real Python recovery, unchanged files, pause gap.')
}
exercise().catch(err=>{console.error(err);process.exitCode=1}).finally(()=>{dispose();fs.rmSync(project,{recursive:true,force:true})})
