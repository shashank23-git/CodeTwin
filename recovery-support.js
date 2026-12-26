'use strict'
// Keep the desktop and portable command on the same execution policy.
const core = require('./core')
const {run} = require('./worker')
const {javaState,javaStrategy,runJava} = require('./java-support')
const {nodeState,validateNodeHistory} = require('./node-files')

const {verifyProject,frameworks} = require('./npm-project')

function capabilities(files,runner='auto') {
  if (frameworks.includes(runner)) {
    return {runner,pythonOnly:false,javaOnly:false,javaTestable:false,...nodeState(files,runner)}
  }
  return {runner,pythonOnly:Object.keys(files).every(core.safeName),...javaState(files),...nodeState(files)}
}

function recoveryFor(files,python,root,session={}) {
  const state = capabilities(files,session.runner)
  if (state.runner!=='auto') {
    const runner=state.runner
    if (!frameworks.includes(runner) || !state.nodeTestable)
      throw Error('Select source and .test or .spec files for Jest or Vitest.')
    const {runFramework}=require('./framework-worker')
    const {planNode}=require('./node-replay')
    const execute=async (f,token)=>{
      verifyProject(root,session)
      const result=await runFramework(f,token,root,runner)
      verifyProject(root,session)
      return result
    }
    return {kind:runner,execute,strategy:{validate:h=>validateNodeHistory(h,runner),plan:planNode}}
  }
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
