'use strict'
// Shared engine in a checkout or an isolated, portable release.
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const crypto = require('node:crypto')
const packed = path.join(__dirname,'runtime')
const runtime = fs.existsSync(packed) ? packed : path.resolve(__dirname,'..')
const core = require(path.join(runtime,'core.js'))
const {safeName,sourcePath} = require(path.join(runtime,'source-files.js'))
const {projectSettings} = require(path.join(runtime,'npm-project.js'))
const {scopeReport} = require(path.join(runtime,'scope-report.js'))
const engine = require(path.join(runtime,'engine.js'))
const {capabilities,recoveryFor} = require(path.join(runtime,'recovery-support.js'))
const python = process.env.CODETWIN_PYTHON || (process.platform==='win32'?'python':'python3')
const root = fs.realpathSync(process.cwd())
const dir = path.resolve(process.env.CODETWIN_DATA_DIR || path.join(os.homedir(),'.codetwin','cli'))
const key = crypto.createHash('sha256').update(root).digest('hex')
const file = path.join(dir,key+'.json')
const [action='help',...args] = process.argv.slice(2)
function need(ok,why){if(!ok)throw Error(why)}
function checkNames(names){
  need(names.length>0 && names.length<=32 && names.every(safeName) &&
    new Set(names.map(x=>x.toLowerCase())).size===names.length,
    'Select 1–32 distinct project files. Use forward slashes for nested paths.')
}
function snapshot(names){
  checkNames(names)
  const files={}
  let total=0
  for(const name of names){
    const full=sourcePath(root,name)
    const info=fs.lstatSync(full)
    need(info.isFile() && info.nlink===1 && info.size<=131072,'Only regular, unlinked source files up to 128 KiB each are supported.')
    total+=info.size
    need(total<=262144,'Select at most 256 KiB per checkpoint.')
    const value=fs.readFileSync(full,'utf8')
    need(!value.includes('\0')&&!value.includes('\ufffd'),'Expected UTF-8 source.')
    files[name]=value
  }
  return files
}
function storage(){
  const rel=path.relative(root,dir)
  need(path.isAbsolute(rel)||rel==='..'||rel.startsWith('..'+path.sep),'Keep CodeTwin data outside the project.')
  fs.mkdirSync(dir,{recursive:true,mode:0o700})
  need(fs.lstatSync(dir).isDirectory(),'Refusing redirected session storage.')
}
function save(s){
  const data=JSON.stringify(s)
  need(Buffer.byteLength(data)<=33554432,'Session storage limit reached.')
  const next=file+'.'+crypto.randomUUID()+'.pending'
  try{
    fs.writeFileSync(next,data,{flag:'wx',mode:0o600})
    fs.renameSync(next,file)
  } finally {fs.rmSync(next,{force:true})}
}
function load(){
  need(fs.existsSync(file),'No baseline here. Start a session with explicit source files first.')
  const info=fs.lstatSync(file)
  need(info.isFile()&&info.size<=33554432,'Invalid local session.')
  const s=JSON.parse(fs.readFileSync(file,'utf8'))
  need(s.events?.length && s.events.length<=100,'Invalid checkpoints.')
  return s
}
function status(s){
  const files=Object.keys(s.events[0].files)
  return {files,...capabilities(s.events[0].files,s.runner),checkpoints:s.events.map(e=>({id:e.id,changed:e.changed}))}
}
async function recover(s){
  const last=s.events.at(-1)
  let runs=0
  const {execute,strategy}=recoveryFor(last.files,python,root,s)
  const r=await engine.search(s.events,files=>{
    runs++
    return execute(files)
  },()=>false,python,strategy)
  if(!s.example)need(JSON.stringify(snapshot(Object.keys(last.files)))===JSON.stringify(last.files),
    'The project changed during verification. Discarding the preview.')
  const summary={previewOnly:true,runs,reason:r.reason,log:r.log}
  if(r.files){
    const name=r.skip.name
    const before=last.files[name].split('\n'),after=r.files[name].split('\n')
    const diff=before.flatMap((line,i)=>line===after[i]?[]:[{line:i+1,before:line,after:after[i]}])
    return {...summary,checkpoint:r.skip.id,file:name,tests:r.tests,diff}
  }
  return summary
}
async function main(){
  if(action==='help')return {commands:['demo','start [--runner jest|vitest] <filenames>','status','review [filename:function]','checkpoint','recover --run-tests','forget --confirm']}
  if(action==='demo'){
    need(!args.length,'Use demo without arguments.')
    const {checkout}=require(path.join(runtime,'example.js'))
    return recover(checkout(require(path.join(runtime,'fixture.json')),'overlap'))
  }
  need(['start','checkpoint','review','status','recover','forget'].includes(action),'Unknown CodeTwin command.')
  storage()
  const changesState=['start','checkpoint','forget'].includes(action)
  const lock=file+'.lock'
  if(changesState)fs.writeFileSync(lock,'',{flag:'wx',mode:0o600})
  try{
    if(action==='start'){
      need(!fs.existsSync(file),'This project already has a baseline. Use status or explicitly forget it first.')
      const explicit=args[0]==='--runner'
      if(explicit)need(['jest','vitest'].includes(args[1]),'Choose jest or vitest.')
      const settings=projectSettings(root,explicit?args[1]:'auto')
      const s=Object.assign(core.begin(snapshot(explicit?args.slice(2):args)),settings)
      save(s)
      return status(s)
    }
    if(action==='forget'){
      need(args.length===1 && args[0]==='--confirm','Confirm deletion of the local CodeTwin session first.')
      fs.rmSync(file,{force:true})
      return {forgotten:true}
    }
    const s=load()
    if(action==='status')return status(s)
    const last=s.events.at(-1)
    const files=snapshot(Object.keys(last.files))
    if(action==='review'){
      need(args.length<=1,'Review accepts a single file or function scope.')
      return {since:last.id,...scopeReport(last.files,files,args[0]||'',python)}
    }
    if(action==='checkpoint'){
      need(!args.length,'Use checkpoint without arguments.')
      need(s.events.length<100,'Session contains 100 checkpoints.')
      if(core.capture(s,files,'Manual'))save(s)
      return status(s)
    }
    need(args.length===1&&args[0]==='--run-tests','Recovery needs permission to run trusted tests.')
    core.capture(s,files,'Current files')
    return await recover(s)
  }finally{ if(changesState)fs.rmSync(lock,{force:true}) }
}
main().then(r=>console.log(JSON.stringify(r,null,2))).catch(e=>{
  console.error(JSON.stringify({error:e.message}))
  process.exitCode=1
})
