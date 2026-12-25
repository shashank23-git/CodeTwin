'use strict'
// Only run tests the user trusts. Temporary copies isolate project files,
// but javac and java still have the user's operating-system permissions.
const fs = require('node:fs/promises')
const os = require('node:os')
const path = require('node:path')
const {execFile} = require('node:child_process')
const {randomBytes} = require('node:crypto')
const {performance} = require('node:perf_hooks')
const {validateJavaFiles, isJavaTest} = require('./java-files')

// Windows Oracle javapath launchers can fail even when a full JDK is
// installed. Keep explicit overrides first and never change system settings.
function installedJdk() {
  if (process.platform !== 'win32' || !process.env.ProgramFiles) return
  const fsSync = require('node:fs')
  const root = path.join(process.env.ProgramFiles, 'Java')
  try {
    const choices = fsSync.readdirSync(root,{withFileTypes:true})
      .filter(e=>e.isDirectory() && /^jdk-?\d+(?:\.\d+)*$/.test(e.name) &&
        Number(e.name.match(/\d+/)[0]) >= 17)
      .sort((a,b)=>b.name.localeCompare(a.name,'en',{numeric:true}))
    for (const entry of choices) {
      const home = path.join(root,entry.name)
      if (['java','javac'].every(n=>fsSync.existsSync(path.join(home,'bin',n+'.exe')))) return home
    }
  } catch { /* Fall back to the configured PATH. */ }
}

function executable(name) {
  const override = process.env['CODETWIN_' + name.toUpperCase()]
  if (override) return override
  const home = process.env.JAVA_HOME || installedJdk()
  return home ? path.join(home, 'bin', name + (process.platform === 'win32' ? '.exe' : '')) : name
}

// Require an explicit result from the wrapper. A test printing "pass", calling
// System.exit(0), throwing an unrelated exception, or failing to start cannot
// be counted as a pass or as an assertion failure.
function harness(id) {
  return `import java.lang.reflect.*;
public final class ${id} {
  public static void main(String[] args) throws Exception {
    Class<?> target = Class.forName(args[0], false, ${id}.class.getClassLoader());
    Method main = target.getDeclaredMethod("main", String[].class);
    int flags = main.getModifiers();
    if (!Modifier.isPublic(flags) || !Modifier.isStatic(flags) || main.getReturnType() != void.class)
      throw new NoSuchMethodException();
    try {
      main.invoke(null, (Object) new String[0]);
    } catch (InvocationTargetException error) {
      if (!(error.getCause() instanceof AssertionError)) throw error;
      System.err.println("${id}:fail");
      System.exit(3);
    }
    System.err.println("${id}:pass");
  }
}
`
}

async function runJava(files, token) {
  validateJavaFiles(files)
  const tests = Object.keys(files).filter(isJavaTest).map(n => n.slice(0, -5)).sort()
  const failed = []
  const deadline = performance.now() + 30000
  const id = 'CodeTwinRunner' + randomBytes(12).toString('hex')
  const env = {...process.env}
  for (const key of Object.keys(env)) {
    if (/^(CLASSPATH|JAVA_TOOL_OPTIONS|_JAVA_OPTIONS|JDK_JAVA_OPTIONS|JDK_JAVAC_OPTIONS)$/i.test(key))
      delete env[key]
  }
  function remaining() {
    if (token?.isCancellationRequested) throw Error('Cancelled')
    const ms = Math.ceil(deadline - performance.now())
    if (ms <= 0) throw Error('Java checks timed out after 30 seconds.')
    return ms
  }
  remaining()
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'codetwin-java-'))

  function launch(name, args) {
    const options = {cwd:dir, env, timeout:remaining(), killSignal:'SIGKILL',
      windowsHide:true, maxBuffer:128 * 1024}
    return new Promise((resolve, reject) => {
      const child = execFile(executable(name), args, options, (error, stdout, stderr) => {
        listener?.dispose()
        if (token?.isCancellationRequested) return reject(Error('Cancelled'))
        if (error?.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER')
          return reject(Error('Java check output exceeded 128 KiB.'))
        if (error?.killed || performance.now() >= deadline)
          return reject(Error('Java checks timed out after 30 seconds.'))
        if (error && typeof error.code !== 'number')
          return reject(Error('Could not run ' + name + '. Set JAVA_HOME to a JDK 17 or newer.'))
        resolve({code:error?.code ?? 0, stderr})
      })
      const listener = token?.onCancellationRequested(() => child.kill('SIGKILL'))
      child.stdin?.on('error', () => {})
      child.stdin?.end()
    })
  }

  try {
    for (const [name, text] of Object.entries(files)) {
      remaining()
      await fs.writeFile(path.join(dir, name), text, {flag:'wx', mode:0o600})
    }
    const wrapper = id + '.java'
    await fs.writeFile(path.join(dir, wrapper), harness(id), {flag:'wx', mode:0o600})
    const compile = await launch('javac', ['--release', '17', '-proc:none', '-encoding', 'UTF-8',
      '-classpath', '.', '-d', '.', ...Object.keys(files), wrapper])
    if (compile.code !== 0) {
      const first = compile.stderr.trim().split(/\r?\n/)[0].slice(0, 240)
      throw Error('Java compilation failed. ' + (first || 'Check the selected files and JDK.'))
    }
    for (const test of tests) {
      const {code, stderr} = await launch('java', ['-ea', '-Xmx256m', '-cp', '.', id, test])
      if (code === 3 && stderr.trimEnd().endsWith(id + ':fail')) failed.push(test)
      else if (code !== 0 || !stderr.trimEnd().endsWith(id + ':pass'))
        throw Error(test + ' did not complete. Check for public static void main(String[] args), runtime errors or early exit.')
    }
    return {status:failed.length ? 'fail' : 'pass', tests, failed}
  } finally {
    await fs.rm(dir, {recursive:true, force:true, maxRetries:3})
  }
}

module.exports = {runJava}
