'use strict'
// Keep the desktop and portable command on the same execution policy.
const core = require('./core')
const {run} = require('./worker')
const {javaState,javaStrategy,runJava} = require('./java-support')
const {nodeState,validateNodeHistory} = require('./node-files')

function capabilities(files) {
  return {pythonOnly:Object.keys(files).every(core.safeName),...javaState(files),...nodeState(files)}
}

function recoveryFor(files,python) {
  const state = capabilities(files)
  if (state.pythonOnly) return {kind:'python', execute:(f,token)=>run(f,python,token)}
  if (state.javaOnly) {
    if (!state.javaTestable) throw Error('Select Java sources and a *Test.java class with a main method.')
    return {kind:'java',execute:runJava,strategy:javaStrategy}
  }
  if (state.nodeLanguage) {
    if (!state.nodeTestable)
      throw Error('Select JavaScript sources and *.test.js or TypeScript sources and *.test.ts for node:test.')
    const {runNode} = require('./node-worker')
    const {planNode} = require('./node-replay')
    return {kind:'node',execute:runNode,strategy:{validate:validateNodeHistory,plan:planNode}}
  }
  throw Error('Select one language for tests and recovery: Python, Java, JavaScript or TypeScript. Mixed recordings support review only.')
}

module.exports = {capabilities,recoveryFor}
