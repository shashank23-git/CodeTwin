'use strict'
const {safeName} = require('./source-files')

const isJavaName = name => safeName(name) && /^[A-Za-z_$][\w$]*\.java$/.test(name)
const isJavaTest = name => isJavaName(name) && name.endsWith('Test.java')

function validateJavaFiles(files) {
  const names = Object.keys(files)
  if (!names.every(isJavaName) || names.length > 32 ||
      new Set(names.map(n=>n.toLowerCase())).size !== names.length ||
      !names.some(isJavaTest) || names.every(isJavaTest))
    throw Error('Select Java sources and at least one *Test.java class with a main method (32 files maximum).')
  let total = 0
  for (const name of names) {
    const text = files[name]
    if (typeof text !== 'string' || text.includes('\0') || Buffer.byteLength(text) > 128*1024)
      throw Error('Expected Java source up to 128 KiB per file.')
    total += Buffer.byteLength(text)
    if (total > 256*1024) throw Error('Java sources exceed 256 KiB.')
  }
}

function validateJavaHistory(points) {
  if (points.length < 2) throw Error('Save at least one change after the baseline.')
  const base = points[0], names = Object.keys(base.files).sort()
  for (const [i,point] of points.entries()) {
    if (point.id !== base.id+i || point.segment !== base.segment)
      throw Error('Recording gap. Choose another baseline.')
    validateJavaFiles(point.files)
    if (names.join('|') !== Object.keys(point.files).sort().join('|')) throw Error('Tracked files changed.')
    if (names.some(n=>isJavaTest(n) && point.files[n] !== base.files[n]))
      throw Error('Tests changed. Choose a new baseline.')
  }
}
module.exports = {isJavaName,isJavaTest,validateJavaFiles,validateJavaHistory}
