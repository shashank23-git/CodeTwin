'use strict'
const fs = require('node:fs')
const path = require('node:path')
const {randomUUID} = require('node:crypto')
const {safeName} = require('./core')

// Walk existing components before creating storage so junctions cannot route a
// restore point into the workspace. The caller supplies per-user VS Code storage.
function directory(dir, create = false) {
  let current = path.parse(dir).root
  for (const part of dir.slice(current.length).split(path.sep).filter(Boolean)) {
    current = path.join(current, part)
    if (create && !fs.existsSync(current)) fs.mkdirSync(current, {mode: 0o700})
    const stat = fs.lstatSync(current)
    if (stat.isSymbolicLink() || !stat.isDirectory()) throw Error('Unsafe directory: ' + current)
  }
}

function unchanged(file, expected) {
  const stat = fs.lstatSync(file)
  if (!stat.isFile() || stat.isSymbolicLink() || stat.nlink !== 1)
    throw Error('Expected an unlinked regular file: ' + path.basename(file))
  if (!fs.readFileSync(file).equals(Buffer.from(expected, 'utf8')))
    throw Error('File changed since preview: ' + path.basename(file))
  return stat.mode & 0o777
}

// Stage next to the destination. A failed write cannot truncate the original.
function replace(file, before, after) {
  directory(path.dirname(file))
  const mode = unchanged(file, before)
  if (!(mode & 0o200)) throw Error('Read-only file: ' + path.basename(file))
  const temp = file + '.' + randomUUID() + '.tmp'
  const fd = fs.openSync(temp, 'wx', 0o600)
  try {
    try {
      fs.writeFileSync(fd, after)
      fs.fsyncSync(fd)
    } finally {
      fs.closeSync(fd)
    }
    fs.chmodSync(temp, mode)
    unchanged(file, before)
    fs.renameSync(temp, file)
  } finally {
    fs.rmSync(temp, {force: true})
  }
}

function prepare(root, expectedFiles, candidateFiles, storageDir, kind = 'python') {
  if (!root || !storageDir) throw Error('Workspace and private storage are required.')
  root = path.resolve(root)
  const backups = path.resolve(storageDir, 'restore')
  const rel = path.relative(root, backups)
  if (!path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + path.sep))
    throw Error('Restore points must be outside the project.')
  const original = {...expectedFiles}, next = {...candidateFiles}
  const names = Object.keys(original)
  // Only the desktop opts into additional languages. The extension keeps its
  // Python-only policy. Accept the original Java boolean for existing clients.
  let validName = safeName
  let protectedFile = n => /^(test_|conftest\.py$)|_test\.py$/i.test(n)
  if (kind === 'java' || kind === true) {
    const java = require('./java-files')
    java.validateJavaFiles(original)
    java.validateJavaFiles(next)
    validName = java.isJavaName
    protectedFile = java.isJavaTest
  } else if (['node','jest','vitest'].includes(kind)) {
    const node = require('./node-files')
    const runner = kind === 'node' ? 'auto' : kind
    node.validateNodeFiles(original,runner)
    node.validateNodeFiles(next,runner)
    validName = node.isNodeName
    protectedFile = node.isNodeTest
  } else if (kind !== 'python') throw Error('Unsupported recovery language.')
  if (names.length !== Object.keys(next).length ||
      new Set(names.map(n => n.toLowerCase())).size !== names.length ||
      names.some(n => !validName(n) || typeof original[n] !== 'string' || typeof next[n] !== 'string'))
    throw Error('Invalid tracked file set.')
  const edits = names.filter(n => original[n] !== next[n])
  if (edits.length !== 1 || protectedFile(edits[0]))
    throw Error('Expected exactly one changed source file outside the tests.')
  const name = edits[0], target = path.join(root, name)
  let restorePoint, state = 'ready'
  function check(files) {
    const checked = new Set()
    for (const n of names) {
      const file = path.join(root,n)
      const dir = path.dirname(file)
      if (!checked.has(dir)) {
        directory(dir)
        checked.add(dir)
      }
      unchanged(file,files[n])
    }
  }
  check(original)
  return {
    name,
    get restorePoint() { return restorePoint },
    async apply(verify) {
      if (state !== 'ready' || typeof verify !== 'function') throw Error('A fresh preview and verifier are required.')
      check(original)
      directory(backups, true)
      const folder = fs.mkdtempSync(path.join(backups, 'patch-'))
      restorePoint = path.join(folder, name)
      directory(path.dirname(restorePoint),true)
      fs.writeFileSync(restorePoint, original[name], {flag: 'wx', mode: 0o600, flush: true})
      unchanged(restorePoint, original[name])
      check(original)
      replace(target, original[name], next[name])
      state = 'verifying'
      try {
        if (await verify() !== true) throw Error('Post-apply checks failed.')
        check(next)
        state = 'applied'
        return true
      } catch (err) {
        state = 'failed'
        try {
          replace(target, next[name], original[name])
        } catch (restoreError) {
          throw Error('Could not safely restore ' + name + '. Original saved at ' +
            restorePoint + '. ' + restoreError.message, {cause: err})
        }
        throw Error('Original restored. ' + (err?.message || String(err)), {cause: err})
      }
    },
    undo() {
      if (state !== 'applied') throw Error('No verified change to undo.')
      replace(target, next[name], original[name])
      state = 'undone'
      return true
    }
  }
}

module.exports = {prepare}
