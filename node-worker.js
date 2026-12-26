'use strict'
// Run only trusted tests. Temporary files protect the original checkout, but
// the child process has the same operating-system permissions as the user.
const fs = require('node:fs/promises')
const os = require('node:os')
const path = require('node:path')
const {execFile} = require('node:child_process')
const {performance} = require('node:perf_hooks')
const {validateNodeFiles,isNodeTest} = require('./node-files')

// Written as a standalone CommonJS reporter beside the temporary files. Never
// interpret console logs, arbitrary exception messages or TAP text as results.
async function* reporter(events) {
  const {AssertionError} = require('node:assert')
  const path = require('node:path')
  const results = []
  let summary, invalid = false
  for await (const {type,data} of events) {
    if (type === 'test:summary') {
      if (summary) invalid = true
      summary = data
      continue
    }
    if (type !== 'test:pass' && type !== 'test:fail') continue
    const file = data.file ? path.relative(process.cwd(),data.file).split(path.sep).join('/') : ''
    const failed = type === 'test:fail'
    const err = data.details?.error
    // Node can synthesize a "passing" file entry when it ran zero tests.
    if (results.length >= 256 || !file || !data.name?.trim() || data.name.length > 256 ||
        /[\x00-\x1f\x7f]/.test(data.name) || data.name.endsWith(file) ||
        data.nesting !== 0 || data.details?.type === 'suite' || data.skip || data.todo ||
        (failed && (err?.failureType !== 'testCodeFailure' || !(err.cause instanceof AssertionError)))) {
      invalid = true
      continue
    }
    results.push({file,name:data.name,failed})
  }
  yield JSON.stringify({results,summary,invalid})
}

async function readResults(report, names, code) {
  const incomplete = () => Error('Incomplete Node checks. Use named top-level node:test cases with assertions in every test file. Check imports, syntax, skipped tests and runtime errors.')
  let reportData
  try {
    const stat = await fs.lstat(report)
    if (!stat.isFile() || stat.nlink !== 1 || stat.size > 512*1024) throw incomplete()
    reportData = JSON.parse(await fs.readFile(report,'utf8'))
  } catch { throw incomplete() }
  const {results,summary,invalid} = reportData
  const counts = summary?.counts
  if (invalid || !counts || !results.length || counts.tests !== results.length ||
      counts.cancelled || counts.skipped || counts.todo || counts.suites) throw incomplete()
  const tests = [], failed = [], missing = new Set(names)
  for (const row of results) {
    if (!names.includes(row.file)) throw incomplete()
    missing.delete(row.file)
    const id = row.file + ' :: ' + row.name
    if (tests.includes(id)) throw Error('Duplicate test name in ' + row.file + '. Choose distinct names.')
    tests.push(id)
    if (row.failed) failed.push(id)
  }
  if (missing.size || counts.failed !== failed.length || counts.passed !== tests.length-failed.length ||
      summary.success !== (failed.length === 0) || code !== (failed.length ? 1 : 0)) throw incomplete()
  return {status:failed.length?'fail':'pass',tests:tests.sort(),failed:failed.sort()}
}

async function runNode(files, token) {
  validateNodeFiles(files)
  const [major,minor] = process.versions.node.split('.').map(Number)
  if (major < 22 || (major === 22 && minor < 18) || (major === 23 && minor < 6))
    throw Error('Use Node.js 22.18 or a newer LTS release for JavaScript and TypeScript tests.')
  const names = Object.keys(files).filter(isNodeTest).sort()
  const env = Object.fromEntries(Object.entries(process.env).filter(([key])=>!/^NODE_/i.test(key)))
  const deadline = performance.now() + 30000
  function remaining() {
    if (token?.isCancellationRequested) throw Error('Cancelled')
    const ms = Math.ceil(deadline - performance.now())
    if (ms <= 0) throw Error('Node checks timed out after 30 seconds.')
    return ms
  }
  remaining()
  const dir = await fs.mkdtemp(path.join(os.tmpdir(),'codetwin-node-'))
  try {
    const write = async (name,text) => {
      const file=path.join(dir,name)
      await fs.mkdir(path.dirname(file),{recursive:true})
      await fs.writeFile(file,text,{flag:'wx',mode:0o600})
    }
    for (const [name,text] of Object.entries(files)) {
      remaining()
      await write(name,text)
    }
    await write('package.json','{"private":true}')
    await write('reporter.cjs','module.exports = ' + reporter.toString())
    // One process for the whole suite so timeout and cancellation cannot leave
    // a Node test-runner subprocess behind.
    const args = ['--max-old-space-size=256','--test','--experimental-test-isolation=none',
      '--test-reporter=./reporter.cjs','--test-reporter-destination=results.json',...names]
    const options = {env,cwd:dir,timeout:remaining(),windowsHide:true,killSignal:'SIGKILL',maxBuffer:128*1024}
    const code = await new Promise((resolve,reject)=>{
      const child = execFile(process.execPath,args,options,error=>{
        listener?.dispose()
        if (token?.isCancellationRequested) return reject(Error('Cancelled'))
        if (error?.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER')
          return reject(Error('Node check output exceeded 128 KiB.'))
        if (error?.killed || performance.now() >= deadline)
          return reject(Error('Node checks timed out after 30 seconds.'))
        if (error && error.code !== 1) return reject(Error('Node test process did not complete.'))
        resolve(error?.code ?? 0)
      })
      const listener = token?.onCancellationRequested(()=>child.kill('SIGKILL'))
      child.stdin?.on('error',()=>{})
      child.stdin?.end()
    })
    return await readResults(path.join(dir,'results.json'),names,code)
  } finally {
    await fs.rm(dir,{recursive:true,force:true,maxRetries:3})
  }
}

module.exports = {runNode}
