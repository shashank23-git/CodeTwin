'use strict'
// Like the built-in runners, these checks execute trusted code with the
// caller's permissions. Only selected checkpoint files go into the work tree.
const fs = require('node:fs/promises')
const path = require('node:path')
const os = require('node:os')
const childProcess = require('node:child_process')
const {performance} = require('node:perf_hooks')
const {validateNodeFiles,isNodeTest} = require('./node-files')

const incomplete = () => Error('Incomplete framework checks. Check imports, test setup, skipped tests and the selected files.')

function parseReport(report, dir, names, code) {
  const missing = new Set(names), ids = new Set(), failed = []
  if (!Array.isArray(report?.testResults) || !names.length || report.wasInterrupted ||
      report.numRuntimeErrorTestSuites || report.numPendingTests || report.numTodoTests ||
      report.numPendingTestSuites || report.snapshot?.failure) throw incomplete()
  for (const suite of report.testResults) {
    if (typeof suite?.name !== 'string' || !Array.isArray(suite.assertionResults) ||
        !suite.assertionResults.length) throw incomplete()
    const file = path.relative(dir,path.resolve(dir,suite.name)).split(path.sep).join('/')
    if (!missing.delete(file)) throw incomplete()
    let suiteFailed = false
    for (const row of suite.assertionResults) {
      const title = typeof row?.fullName === 'string' && row.fullName.trim()
      if (!title || title.length > 512 || /[\x00-\x1f\x7f]/.test(title) ||
          !['passed','failed'].includes(row.status) || ids.size >= 512) throw incomplete()
      const id = file + ' :: ' + title
      if (ids.has(id)) throw Error('Duplicate test name in '+file+'. Use distinct test names.')
      ids.add(id)
      if (row.status === 'failed') {
        failed.push(id)
        suiteFailed = true
      }
    }
    if (suite.status !== (suiteFailed ? 'failed' : 'passed')) throw incomplete()
  }
  if (missing.size || !ids.size || report.numTotalTests !== ids.size ||
      report.numPassedTests !== ids.size-failed.length || report.numFailedTests !== failed.length ||
      report.success !== (failed.length === 0) || code !== (failed.length ? 1 : 0)) throw incomplete()
  return {status:failed.length?'fail':'pass',tests:[...ids].sort(),failed:failed.sort()}
}

async function json(file) {
  const stat = await fs.lstat(file)
  if (!stat.isFile() || stat.nlink !== 1 || stat.size > 2*1024*1024) throw incomplete()
  return JSON.parse(await fs.readFile(file,'utf8'))
}

// Resolve bare imports using the user's installed dependencies. Keep relative
// imports in the temporary copy so a missing file cannot use the live version.
function resolvePackages(projectEntry) {
  return {
    name:'codetwin-dependencies', enforce:'pre',
    resolveId(id,importer,options) {
      if (!importer || !/^(@[a-zA-Z0-9._-]+\/)?[a-zA-Z0-9_-][a-zA-Z0-9._-]*(?:\/|$)/.test(id) ||
          id.split('/').some(part=>part==='..') || importer.includes('/node_modules/')) return
      return this.resolve(id,projectEntry,{...options,skipSelf:true})
    }
  }
}

// An isolated TypeScript transform handles ESM and automatic React JSX for
// Jest without loading the project's Babel plugins, Jest settings or tsconfig.
function transform(source,filename) {
  const result = ts.transpileModule(source,{fileName:filename,reportDiagnostics:true,
    compilerOptions:{allowJs:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,
      jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}})
  if (result.diagnostics?.some(d=>d.category===ts.DiagnosticCategory.Error))
    throw Error('Cannot transpile '+filename)
  return {code:result.outputText}
}

async function command(dir,runner,names,files,root) {
  const modules = path.join(root,'node_modules')
  const bin = runner==='jest'?'bin/jest.js':'vitest.mjs'
  const cli = path.join(modules,runner,bin)
  if (!(await fs.stat(cli).catch(()=>null))?.isFile()) throw Error('Missing local '+runner+' CLI.')
  const write = (name,body)=>fs.writeFile(path.join(dir,name),body,{flag:'wx',mode:0o600})
  if (runner === 'jest') {
    const config = {rootDir:dir,cacheDirectory:path.join(dir,'.jest-cache'),
      testEnvironment:'node',watchman:false,modulePaths:[modules],transform:{}}
    const ts = path.join(modules,'typescript','lib','typescript.js')
    if ((await fs.stat(ts).catch(()=>null))?.isFile()) {
      await write('ct-transform.cjs','const ts = require('+JSON.stringify(ts)+'); module.exports={process:'+transform.toString()+'}')
      config.transform['^.+\\.[jt]sx?$'] = '<rootDir>/ct-transform.cjs'
    } else if (Object.keys(files).some(n=>!n.endsWith('.js'))) {
      throw Error('Jest needs a local typescript installation for JSX or TypeScript.')
    }
    await write('ct-jest.json',JSON.stringify(config))
    return [cli,'--config=./ct-jest.json','--ci','--runInBand','--no-cache','--json',
      '--outputFile=./ct-results.json','--runTestsByPath',...names]
  }
  const config = {server:{fs:{allow:[dir,modules]}},cacheDir:'.vite-cache',esbuild:{jsx:'automatic'},test:{
    include:names,environment:'node',globals:true,pool:'threads',fileParallelism:false,
    maxWorkers:1,allowOnly:false,watch:false}}
  const entry=path.join(root,'package.json').split(path.sep).join('/')
  await write('ct-vitest.config.mjs',resolvePackages.toString()+'\nexport default { ...'+
    JSON.stringify(config)+',plugins:[resolvePackages('+JSON.stringify(entry)+')] }')
  return [cli,'run','--config=./ct-vitest.config.mjs','--reporter=json','--outputFile=./ct-results.json']
}

async function runFramework(files, token, root, runner) {
  if (!['jest','vitest'].includes(runner) || !root) throw Error('Choose a local Jest or Vitest project.')
  validateNodeFiles(files,runner)
  const names = Object.keys(files).filter(isNodeTest).sort()
  const deadline = performance.now()+30000
  function remaining() {
    if (token?.isCancellationRequested) throw Error('Cancelled')
    const ms = Math.ceil(deadline-performance.now())
    if (ms<=0) throw Error('Framework checks timed out after 30 seconds.')
    return ms
  }
  remaining()
  let temp=await fs.realpath(os.tmpdir())
  // Vite interprets a hash in a module path as a URL fragment. Some Windows
  // app containers include that character in their redirected temp path.
  if (runner==='vitest' && /[#?]/.test(temp)) {
    const standard=process.platform==='win32' ? path.join(os.homedir(),'AppData','Local','Temp') : '/tmp'
    temp=await fs.realpath(standard)
    if (/[#?]/.test(temp)) throw Error('Vitest needs a temporary directory without # or ? in its path.')
  }
  const dir = await fs.mkdtemp(path.join(temp,'codetwin-'+runner+'-'))
  try {
    for (const [name,text] of Object.entries(files)) {
      const file = path.join(dir,name)
      await fs.mkdir(path.dirname(file),{recursive:true})
      await fs.writeFile(file,text,{flag:'wx',mode:0o600})
    }
    await fs.writeFile(path.join(dir,'package.json'),'{"private":true}',{flag:'wx',mode:0o600})
    const args = await command(dir,runner,names,files,path.resolve(root))
    const env = Object.fromEntries(Object.entries(process.env)
      .filter(([k])=>!/^(?:NODE_|NPM_|VITE|JEST_|BABEL_|INIT_CWD$|ESBUILD_BINARY_PATH$)/i.test(k)))
    Object.assign(env,{CI:'true',NODE_ENV:'test',PWD:dir})
    const options = {cwd:dir,env,timeout:remaining(),killSignal:'SIGKILL',windowsHide:true,maxBuffer:512*1024}
    const code = await new Promise((resolve,reject)=>{
      const child = childProcess.execFile(process.execPath,['--max-old-space-size=512',...args],options,error=>{
        listener?.dispose()
        if (token?.isCancellationRequested) return reject(Error('Cancelled'))
        if (error?.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER') return reject(Error('Too much framework output.'))
        if (error?.killed || performance.now()>=deadline) return reject(Error('Framework checks timed out after 30 seconds.'))
        if (error && error.code!==1) return reject(incomplete())
        resolve(error?.code ?? 0)
      })
      const listener = token?.onCancellationRequested(()=>child.kill('SIGKILL'))
      child.stdin?.on('error',()=>{})
      child.stdin?.end()
    })
    const result = await json(path.join(dir,'ct-results.json')).catch(()=>{throw incomplete()})
    return parseReport(result,dir,names,code)
  } finally {
    await fs.rm(dir,{recursive:true,force:true,maxRetries:4})
  }
}

module.exports = {runFramework,parseReport}
