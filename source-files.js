'use strict'
// Recorder and review inputs. The executable Python worker keeps its own allowlist.
const core = require('./core')
const fs = require('node:fs')
const path = require('node:path')

// Check the same portable relative paths for discovery, explicit CLI selections
// and hooks. A skipped directory cannot be selected by typing it manually.
const ignored = new Set([
  'node_modules','bower_components','vendor','dist','build','coverage','out',
  'target','__pycache__','venv','env','site-packages','__snapshots__',
  'generated','tmp','temp','cache','htmlcov'
])
const segment = /^[\w$][\w$-]*(?:\.[\w$-]+)*$/
const reserved = /^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)/i

function safeFolder(name) {
  return segment.test(name) && !reserved.test(name) && !ignored.has(name.toLowerCase())
}

function safeName(name) {
  if (typeof name !== 'string' || name.length > 255) return false
  const parts = name.split('/')
  const file = parts.pop()
  return parts.length <= 16 && parts.every(safeFolder) && !reserved.test(file) &&
    (core.safeName(file) || (segment.test(file) && /\.(?:java|jsx?|tsx?)$/.test(file)))
}

function isPython(name) {
  return safeName(name) && name.endsWith('.py')
}

function sourceDirectory(root, relative) {
  let current = path.resolve(root)
  const parts = relative ? relative.split('/') : []
  if (parts.length > 16 || relative.length > 255 || !parts.every(safeFolder))
    throw Error('Unsupported source directory.')
  for (const part of ['',...parts]) {
    if (part) current = path.join(current,part)
    const stat = fs.lstatSync(current)
    if (stat.isSymbolicLink() || !stat.isDirectory()) throw Error('Unsafe source directory: '+current)
  }
  return current
}

function sourcePath(root,name) {
  if (!safeName(name)) throw Error('Unsupported source path.')
  const split = name.lastIndexOf('/') + 1
  const dir = sourceDirectory(root,name.substring(0,split-1))
  const file = path.join(dir,name.slice(split))
  const stat = fs.lstatSync(file)
  if (!stat.isFile() || stat.nlink !== 1 || stat.isSymbolicLink())
    throw Error(name+' must be a regular, unlinked file.')
  return file
}

function checkedScope(value, names) {
  const scope = value.trim()
  if (!scope) return ''
  const [name, member, ...extra] = scope.split(':')
  const validMember = isPython(name) ? /^[a-zA-Z_]\w*$/ : /^[a-zA-Z_$][\w$]*$/
  if (!safeName(name) || !names.includes(name) || extra.length || (member !== undefined && !validMember.test(member)))
    throw Error('Choose a tracked file, a scope such as src/Pricing.tsx:discount, or leave the scope blank.')
  return scope
}

module.exports = {safeName, safeFolder, checkedScope, sourceDirectory, sourcePath, isPython}
