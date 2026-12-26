'use strict'
const {safeName} = require('./source-files')
const {frameworks} = require('./npm-project')

function isNodeName(name) {
  return safeName(name) && /\.[jt]sx?$/.test(name) && !/\.d\.ts$/i.test(name)
}

const isNodeTest = name => isNodeName(name) && /\.(test|spec)\.[jt]sx?$/.test(name)

function nodeState(files,runner='auto') {
  const names = Object.keys(files)
  const web = names.length > 0 && names.every(isNodeName)
  const react = names.some(n=>/\.[jt]sx$/.test(n))
  const framework = frameworks.includes(runner)
  const singleJS = names.every(n=>n.endsWith('.js'))
  const singleTS = names.every(n=>n.endsWith('.ts'))
  const nodeLanguage = !web ? '' : react ? 'React' : singleJS ? 'JavaScript' :
    singleTS ? 'TypeScript' : framework ? 'JavaScript / TypeScript' : ''
  const nodeTestable = web && names.length <= 32 && names.some(isNodeTest) &&
    !names.every(isNodeTest) && (framework || (runner==='auto' && (singleJS || singleTS) &&
      !names.some(n=>/\.spec\.[jt]s$/i.test(n))))
  return {nodeLanguage,nodeTestable}
}

function validateNodeFiles(files,runner='auto') {
  const names = Object.keys(files)
  if (!nodeState(files,runner).nodeTestable || new Set(names.map(n=>n.toLowerCase())).size !== names.length)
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

function validateNodeHistory(points,runner='auto') {
  if (points.length < 2) throw Error('Save at least one change after the baseline.')
  const base = points[0], names = Object.keys(base.files).sort()
  for (const [i,point] of points.entries()) {
    if (point.id !== base.id+i || point.segment !== base.segment)
      throw Error('Recording gap. Choose another baseline.')
    validateNodeFiles(point.files,runner)
    if (names.join('|') !== Object.keys(point.files).sort().join('|')) throw Error('Tracked files changed.')
    if (names.some(n=>isNodeTest(n) && point.files[n] !== base.files[n]))
      throw Error('Tests changed. Choose a new baseline.')
  }
}

module.exports = {nodeState,isNodeName,isNodeTest,validateNodeFiles,validateNodeHistory}
