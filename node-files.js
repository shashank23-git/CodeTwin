'use strict'
const {safeName} = require('./source-files')

function isNodeName(name) {
  return safeName(name) && /\.(?:js|ts)$/.test(name) && !/\.d\.ts$/i.test(name)
}

const isNodeTest = name => isNodeName(name) && /\.test\.(?:js|ts)$/.test(name)

function nodeState(files) {
  const names = Object.keys(files)
  const suffix = names[0]?.slice(-3)
  const single = names.length > 0 && names.every(n=>isNodeName(n) && n.endsWith(suffix))
  const nodeLanguage = single ? (suffix === '.js' ? 'JavaScript' : 'TypeScript') : ''
  const nodeTestable = single && names.length <= 32 && names.some(isNodeTest) &&
    !names.every(isNodeTest) && !names.some(n=>/\.spec\.(?:js|ts)$/i.test(n))
  return {nodeLanguage,nodeTestable}
}

function validateNodeFiles(files) {
  const names = Object.keys(files)
  if (!nodeState(files).nodeTestable || new Set(names.map(n=>n.toLowerCase())).size !== names.length)
    throw Error('Select JavaScript sources with *.test.js or TypeScript sources with *.test.ts (32 files maximum).')
  let total = 0
  for (const name of names) {
    const text = files[name]
    if (typeof text !== 'string' || text.includes('\0') || Buffer.byteLength(text) > 128*1024)
      throw Error('Expected JavaScript or TypeScript source up to 128 KiB per file.')
    total += Buffer.byteLength(text)
    if (total > 256*1024) throw Error('Selected sources exceed 256 KiB.')
  }
}

function validateNodeHistory(points) {
  if (points.length < 2) throw Error('Save at least one change after the baseline.')
  const base = points[0], names = Object.keys(base.files).sort()
  for (const [i,point] of points.entries()) {
    if (point.id !== base.id+i || point.segment !== base.segment)
      throw Error('Recording gap. Choose another baseline.')
    validateNodeFiles(point.files)
    if (names.join('|') !== Object.keys(point.files).sort().join('|')) throw Error('Tracked files changed.')
    if (names.some(n=>isNodeTest(n) && point.files[n] !== base.files[n]))
      throw Error('Tests changed. Choose a new baseline.')
  }
}

module.exports = {nodeState,isNodeName,isNodeTest,validateNodeFiles,validateNodeHistory}
