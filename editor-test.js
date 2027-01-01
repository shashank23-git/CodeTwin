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
  StatusBarAlignment:{Left:0},ProgressLocation:{Notification:1},TextEditorRevealType:{InCenterIfOutsideViewport:2},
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
  let source='def two_sum(nums, target):\n    return [0, 0]\n'
  const doc={uri,getText:()=>source,version:1,isClosed:false,
    get lineCount(){return source.split('\n').length},lineAt:line=>({range:{line}})}
  editor.window.activeTextEditor={document:doc}
  async function review(choice,onHint){
    logs.length=0
    const prompts=[]
    editor.window.showInformationMessage=async(text,...actions)=>{
      prompts.push({text,actions})
      if(prompts.length===2)onHint?.()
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
  assert.equal((await review('Next hint',()=>doc.version++)).length,2)
  assert.equal(logs.length,2,'editing invalidates the remaining hint and trace')

  const progress=editor.window.withProgress
  try{
    for(const category of ['pattern_review','wrong_sum']){
      editor.window.withProgress=async()=>({message:'Review',hint:'First?',hints:['First?','Next?'],
        category,logicPath:['Line 2 uses nums'],alternativePath:['Line 4 takes another path'],trace:['Original trace']})
      await review(undefined)
      assert.equal(logs.length,2)
      await review('Show trace')
      const heading=category==='pattern_review'?'Modeled logic path':'Observed logic path'
      assert.ok(logs.includes(heading))
      assert.equal(logs[logs.indexOf(heading)+1],'Line 2 uses nums')
      assert.ok(logs.includes('Line 4 takes another path'))
      assert.equal(logs.at(-1),'Original trace')
    }
  }finally{editor.window.withProgress=progress}
  source=fs.readFileSync(path.join(__dirname,'exercises','student.py'),'utf8')
  doc.version++
  const revealed=[]
  editor.window.showQuickPick=async items=>items.find(item=>item.id==='second_largest')
  editor.window.activeTextEditor.revealRange=(range,mode)=>revealed.push([range.line,mode])
  await review(undefined)
  assert.equal(logs.length,2,'evidence is opt-in')
  await review('Show trace',()=>doc.version++)
  assert.equal(logs.length,2,'stale evidence is not shown')
  assert.deepEqual(revealed,[])
  await review('Show trace')
  assert.deepEqual(logs.slice(2,5),[
    'Review line 7',
    '  Before  largest = 30, second = 20',
    '  After   largest = 30, second = 30'
  ])
  assert.ok(logs[5].trim(),'the trace explains the observed change')
  assert.ok(logs.findIndex(line=>line.startsWith('line '))>5)
  assert.deepEqual(revealed,[[6,editor.TextEditorRevealType.InCenterIfOutsideViewport]])

  source='class Solution:\n def binarySearch(self,a,t):\n  start,end=0,len(a)-1\n'+
    '  while start<=end:\n   m=(start+end)//2\n   if a[m]==t: return m\n'+
    '   if a[m]<t: end=m-1\n   else: start=m+1\n  return -1'
  doc.version++
  editor.window.showQuickPick=async items=>items.find(item=>item.label==='Detect exercise')
  await review('Next hint')
  assert.match(logs[0],/Solution\.binarySearch/)
  assert.deepEqual(logs.slice(3,6),[
    'Review line 7',
    '  Before  start = 0, end = 4',
    '  After   start = 0, end = 1'
  ])
  assert.equal(revealed.length,2)
  source='raise AssertionError()\ndef minimumCapacity(low,high):\n while low<high:\n'+
    '  pivot=(low+high)//2\n  if enough(pivot): high=pivot\n  else: low=pivot'
  doc.version++
  await review(undefined)
  assert.equal(logs.length,2,'static evidence is opt-in')
  await review('Show trace')
  assert.match(logs[0],/minimumCapacity may stall at line 6/)
  assert.ok(logs.includes('Static example (no execution)'))
  assert.ok(!logs.includes('Variables before each line and at return'))
  assert.deepEqual(revealed.pop(),[5,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  editor.window.showQuickPick=async items=>items.find(item=>item.label==='Check patterns only')
  source='raise AssertionError()\ndef dailyTemperatures(values):\n pending=[]\n for v in values:\n'+
    '  while pending[-1]<v and pending: pending.pop()\n  pending.append(v)'
  doc.version++
  await review('Next hint')
  assert.match(logs[0],/Stack in dailyTemperatures may read an empty stack at line 5/)
  assert.deepEqual(revealed.pop(),[4,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='raise AssertionError()\ndef twoSum(prices,budget):\n seen={}\n for pos,cost in enumerate(prices):\n'+
    '  seen[cost]=pos\n  if budget-cost in seen: return [seen[budget-cost],pos]'
  doc.version++
  await review(undefined)
  assert.equal(logs.length,2,'a pair example should stay hidden until requested')
  await review('Show trace')
  assert.match(logs[0],/Pair search in twoSum may reuse one index at line 5/)
  assert.ok(logs.includes('  After   seen = {3: 0}'))
  assert.ok(logs.some(line=>line.includes('prices = [3, 3]')))
  assert.deepEqual(revealed.pop(),[4,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='raise AssertionError()\nclass Solution:\n def climb(self,n):\n  if n<=1: return n\n  return self.climb(n)'
  doc.version++
  await review('Next hint')
  assert.match(logs[0],/Recursion in Solution.climb may repeat the same input at line 5/)
  assert.deepEqual(logs.slice(4,6),['  Before  n = 2','  After   n = 2'])
  assert.deepEqual(revealed.pop(),[4,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='def ways(n):\n a,b=1,1\n for i in range(n):\n  a=b\n  b=a+b\n return b'
  doc.version++
  await review('Show trace')
  assert.match(logs[0],/Dynamic programming in ways may overwrite a previous term at line 4/)
  assert.ok(logs.includes('  After   a = 2, b = 2'))
  assert.deepEqual(revealed.pop(),[3,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='raise AssertionError()\ndef walk(graph,start):\n seen={start}\n q=deque([start])\n'+
    ' while q:\n  u=q.popleft()\n  for v in graph[u]:\n   if v not in seen:\n    seen.add(v)\n    q.append(u)'
  doc.version++
  await review(undefined)
  assert.equal(logs.length,2,'the graph example stays hidden until requested')
  await review('Show trace')
  assert.match(logs[0],/BFS in walk may put the current node back at line 10/)
  assert.ok(logs.includes('  After   q = [0]'))
  assert.deepEqual(revealed.pop(),[9,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='raise AssertionError()\ndef flip(head):\n prev,curr=None,head\n while curr:\n'+
    '  curr.next=prev\n  prev=curr\n  curr=curr.next\n return prev'
  doc.version++
  await review('Next hint')
  assert.match(logs[0],/Linked list in flip may skip the rest of the list at line 7/)
  assert.ok(logs.includes('  After   curr = None'))
  assert.deepEqual(revealed.pop(),[6,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  source='def depth(node):\n if node is None: return 0\n return 1+max(depth(node.left),\n  depth(node.left))'
  doc.version++
  await review('Show trace')
  assert.match(logs[0],/Binary tree in depth may visit the left child twice at line 4/)
  assert.deepEqual(revealed.pop(),[3,editor.TextEditorRevealType.InCenterIfOutsideViewport])
  await review('Show trace',()=>{editor.window.activeTextEditor=undefined})
  assert.equal(revealed.length,2,'do not scroll a background editor')
}
async function exerciseTransitions(){
  const good='def second_largest(nums):\n    values=sorted(set(nums))\n    return values[-2] if len(values)>1 else None\n'
  const bad=fs.readFileSync(path.join(__dirname,'exercises','student.py'),'utf8')
  let source=good
  const doc={uri,getText:()=>source,version:1,isClosed:false}
  editor.workspace.textDocuments=[doc]
  editor.window.activeTextEditor={document:doc}
  editor.window.showQuickPick=async(items,opt)=>opt?.canPickMany?
    items.filter(item=>item.label==='pricing.py'):items.find(item=>item.id==='second_largest')
  const prompts=[]
  let stale=false
  editor.window.showInformationMessage=async(text,...actions)=>{
    if(actions[0]?.modal)return actions[1]
    prompts.push({text,actions})
    if(stale)doc.version++
    if(actions.includes('Compare edits'))return 'Compare edits'
  }
  diffs.length=0
  await cmd('start')
  await cmd('exercise')
  assert.deepEqual(prompts.at(-1).actions,[])
  source=bad
  doc.version++
  await cmd('exercise')
  assert.match(prompts.at(-1).text,/Last pass #0\. First failed check #1\./)
  assert.deepEqual(prompts.at(-1).actions,['Give me a hint','Compare edits'])
  assert.deepEqual(diffs,[[good,bad]])
  source=good
  doc.version++
  await cmd('exercise')
  assert.match(prompts.at(-1).text,/Passing again at #2\. Last failed check #1\./)
  assert.deepEqual(prompts.at(-1).actions,['Compare edits'])
  assert.deepEqual(diffs,[[good,bad],[bad,good]])
  source=bad
  doc.version++
  stale=true
  await cmd('exercise')
  stale=false
  assert.ok(prompts.at(-1).actions.includes('Compare edits'))
  assert.equal(diffs.length,2,'an edit while the prompt is open invalidates the comparison')
  await cmd('toggle')
  source=good
  doc.version++
  await cmd('toggle')
  await cmd('exercise')
  assert.deepEqual(prompts.at(-1).actions,[],'a paused session gap resets exercise history')
  assert.equal(diffs.length,2)
  await cmd('stop')
  editor.workspace.textDocuments=[]
  editor.window.activeTextEditor=undefined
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
  await exerciseTransitions()
  console.log('Passed: exercise hints and traces, local saves, reopen, compare, denied run, approved real Python recovery, unchanged files, pause gap.')
}
exercise().catch(err=>{console.error(err);process.exitCode=1}).finally(()=>{dispose();fs.rmSync(project,{recursive:true,force:true})})
