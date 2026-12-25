'use strict'
const {isJavaName,isJavaTest,validateJavaHistory} = require('./java-files')
const {planJava} = require('./java-replay')
const {runJava} = require('./java-worker')

function javaState(files) {
  const names = Object.keys(files)
  const javaOnly = names.length > 0 && names.every(isJavaName)
  const javaTestable = javaOnly && names.length <= 32 &&
    names.some(isJavaTest) && !names.every(isJavaTest)
  return {javaOnly,javaTestable}
}

module.exports = {javaState, runJava, javaStrategy:{validate:validateJavaHistory,plan:planJava}}
