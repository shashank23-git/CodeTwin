'use strict'
const fs = require('node:fs')
const path = require('node:path')
const {TextDecoder} = require('node:util')
const core = require('./core')
const {safeName,safeFolder,sourceDirectory,sourcePath} = require('./source-files')
const {History} = require('./history')

const MAX_FILE = 128 * 1024
const MAX_TOTAL = 256 * 1024
const LIMIT = 120
const UNSTABLE = Symbol('save in progress')
class SourceChanged extends Error {}
// Keep an initial BOM as part of the saved text, just like the original bytes.
const utf8 = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true})

function directory(dir) {
  const st = fs.lstatSync(dir)
  if (!st.isDirectory() || st.isSymbolicLink()) throw Error('Select a real directory, not a link.')
  return fs.realpathSync(dir)
}

function eligible(st) {
  return st.isFile() && Number(st.nlink) === 1 && st.size <= MAX_FILE
}

function listFiles(root) {
  const dir = directory(root)
  const files = [], pending = ['']
  let scanned = 0
  while (pending.length) {
    const relative = pending.pop()
    let folder
    try { folder = fs.opendirSync(sourceDirectory(dir,relative)) }
    catch (err) {
      if (!relative) throw err
      continue // Removed, unreadable or redirected while scanning.
    }
    try {
      let entry
      while ((entry = folder.readSync())) {
        if (++scanned > 20000 || files.length >= 4096)
          throw Error('Project too large to list. Select a smaller source folder.')
        if (entry.isSymbolicLink()) continue
        const name = relative ? relative+'/'+entry.name : entry.name
        if (entry.isDirectory()) {
          if (safeFolder(entry.name)) pending.push(name)
        } else if (entry.isFile() && safeName(name)) {
          try {
            if (eligible(fs.lstatSync(path.join(dir,name)))) files.push(name)
          } catch { /* An editor may replace the file during enumeration. */ }
        }
      }
    } finally { folder.closeSync() }
  }
  return files.sort()
}

function sameFile(a,b) {
  return ['dev','ino','size','mtimeNs','ctimeNs','nlink'].every(key => a[key] === b[key])
}

function readSource(dir, name, remaining) {
  const filename = sourcePath(dir, name)
  const st = fs.lstatSync(filename, {bigint:true})
  if (!eligible(st)) throw Error(name+' must be a regular, unlinked file up to 128 KiB.')
  if (st.size > remaining) throw Error('Selected files exceed 256 KiB.')
  const fd = fs.openSync(filename,fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0))
  try {
    if (!sameFile(st,fs.fstatSync(fd,{bigint:true}))) throw new SourceChanged(name+' changed while opening.')
    const bytes = Buffer.alloc(Number(st.size)+1)
    let read = 0
    while (read < bytes.length) {
      const n = fs.readSync(fd,bytes,read,bytes.length-read,null)
      if (!n) break
      read += n
    }
    if (read !== Number(st.size) || !sameFile(st, fs.fstatSync(fd,{bigint:true})) ||
        !sameFile(st, fs.lstatSync(sourcePath(dir,name),{bigint:true}))) throw new SourceChanged(name+' changed while reading.')
    const data = bytes.subarray(0,read)
    if (data.includes(0)) throw Error(name+' appears to be binary.')
    try { return {text:utf8.decode(data),size:read} }
    catch { throw Error(name+' must contain valid UTF-8.') }
  } finally { fs.closeSync(fd) }
}

// Never put snapshots inside the project, even through a redirected storage path.
function checkStore(root,dir) {
  let existing = dir
  while (!fs.existsSync(existing)) {
    const parent = path.dirname(existing)
    if (parent === existing) throw Error('History storage unavailable.')
    existing = parent
  }
  const real = path.resolve(directory(existing), path.relative(existing,dir))
  const rel = path.relative(root,real)
  if (!path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..'+path.sep))
    throw Error('History storage must be outside the project.')
}

class Recorder {
  constructor(root,names,storageDir) {
    this.root = directory(root)
    if (!Array.isArray(names) || names.length === 0 ||
        names.some(n => !safeName(n)) ||
        new Set(names.map(n => n.toLowerCase())).size !== names.length)
      throw Error('Select distinct project files and use forward slashes for nested paths.')
    this.names = Object.freeze([...names].sort())
    if (!storageDir) throw Error('Select local history storage.')
    this.storage = path.resolve(storageDir)
    checkStore(this.root,this.storage)
    this.history = new History(this.storage)
    this.error = ''
  }
  read() {
    if (directory(this.root) !== this.root) throw Error('Project directory changed.')
    const files = {}
    let left = MAX_TOTAL
    for (const name of this.names) {
      const {text,size} = readSource(this.root,name,left)
      files[name] = text
      left -= size
    }
    return files
  }
  save() {
    const s = this.session
    if (!s) throw Error('Start a session first.')
    const dir = path.join(this.storage,'sessions')
    checkStore(this.root,this.storage)
    checkStore(this.root,dir)
    const pending = path.join(dir,s.start+'.json.pending')
    if (fs.lstatSync(pending,{throwIfNoEntry:false})) throw Error('Unfinished history write. Recording paused.')
    this.history.save(s)
  }
  start(settings={}) {
    if (this.session) throw Error('Recorder already started.')
    const files = this.read()
    let now = Date.now()
    const ids = new Set(this.history.list())
    while (ids.has(now)) now++
    this.session = core.begin(files,now)
    this.session.source = 'desktop'
    if (settings.runner) this.session.runner=settings.runner
    if (settings.projectHash) this.session.projectHash=settings.projectHash
    try { this.save() }
    catch (err) { this.session = undefined; throw err }
    return this.session
  }
  _same(a,b) { return b && this.names.every(name => a[name] === b[name]) }
  _gap(err) {
    this.pending = undefined
    this.error = err.message
    core.pause(this.session)
    try { this.save() }
    catch (writeError) { this.error = writeError.message }
  }
  _capture(files,reason,force=false) {
    this.pending = undefined
    const s = this.session
    const event = core.capture(s,files,reason,Date.now(),force)
    if (s.events.length >= LIMIT) core.stop(s)
    if (event) this.save()
    return event
  }
  poll() {
    const s = this.session
    if (s?.state !== 'recording') return
    try {
      const files = this.read()
      if (this._same(files,s.events.at(-1).files)) { this.pending = undefined; return }
      if (this.pending !== UNSTABLE && this._same(files,this.pending)) return this._capture(files,'Saved change')
      this.pending = files
    } catch (err) {
      // A save can overlap one poll. Discard both samples and keep live
      // review waiting until two fresh reads agree. All other errors and
      // consecutive unstable reads still interrupt the recording.
      if (err instanceof SourceChanged && this.pending !== UNSTABLE) {
        this.pending = UNSTABLE
        return
      }
      this._gap(err)
    }
  }
  _flush(reason,force=false) {
    if (this.session?.state !== 'recording') return
    try {
      const files = this.read()
      if (!this._same(files,this.read())) throw Error('Files are still changing. Resume after saving.')
      return this._capture(files,reason,force)
    } catch (err) { this._gap(err); if (force) throw err }
  }
  manual() {
    if (this.session?.state !== 'recording') throw Error('Recording is not active.')
    return this._flush('Manual',true)
  }
  pause() {
    const s = this.session
    if (s?.state === 'recording') {
      this._flush('Before pause')
      if (s.state === 'recording') { core.pause(s); this.save() }
    }
    return s
  }
  resume() {
    const s = this.session
    if (s?.state !== 'paused') throw Error('Recording is not paused.')
    try {
      core.resume(s,this.read())
      if (s.events.length >= LIMIT) core.stop(s)
      this.error = ''
      this.save()
      return s
    } catch (err) { this._gap(err); throw err }
  }
  stop() {
    const s = this.session
    if (s && s.state !== 'stopped') {
      this._flush('Final change')
      core.stop(s)
      this.save()
    }
    return s
  }
}

module.exports = {Recorder,listFiles}
