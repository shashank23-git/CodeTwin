'use strict'
const fs=require('node:fs/promises')
const path=require('node:path')
const os=require('node:os')
const {execFile}=require('node:child_process')
const {safeName}=require('./core')

async function run(files,python,token,exercise) {
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'codetwin-'))
  try {
    for(const [name,body] of Object.entries(files)) {
      if(!safeName(name))throw Error('Unsupported file name')
      // ast.parse receives decoded text. Drop a UTF-8 signature only in
      // the temporary exercise copy, as Python does for imported modules.
      const source=exercise && name==='student.py' ? body.replace(/^\uFEFF/,'') : body
      await fs.writeFile(path.join(dir,name),source,{flag:'wx',mode:0o600})
    }
    if(token?.isCancellationRequested) throw Error('Cancelled')
    return await new Promise((resolve,reject)=>{
      const args=exercise?[path.join(__dirname,'exercise.py'),exercise]:[path.join(__dirname,'runner.py')]
      const sub=execFile(python,['-I','-B',...args],{
        cwd:dir,timeout:30000,windowsHide:true,maxBuffer:128*1024,killSignal:'SIGKILL'
      },(err,out)=>{
        listener?.dispose()
        if (err) return reject(Error(err.code==='ENOENT'?'Python not found. Set codetwin.python to your Python executable.':
          err.killed?'Test cancelled or timed out.':'Python test runner failed. Check imports and test setup.'))
        try {resolve(JSON.parse(out.trim()))} catch {reject(Error('Unreadable test result. Check for import-time output.'))}
      })
      // There is no terminal feeding this pipe. A submission that reads
      // stdin must see EOF instead of blocking the review until timeout.
      sub.stdin?.end()
      const listener=token?.onCancellationRequested(()=>sub.kill('SIGKILL'))
    })
  } finally {
    await fs.rm(dir,{recursive:true,force:true,maxRetries:3})
  }
}
module.exports={run}
