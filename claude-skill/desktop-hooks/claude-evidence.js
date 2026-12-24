'use strict'
const {createHash} = require('node:crypto')
const digest = text => createHash('sha256').update(text).digest('hex')
const MAX_LENGTH = 128 * 1024
const TTL = 5 * 60 * 1000

// Model only the literal transformation named by the hook. A failed match
// leaves the ordinary file watcher in charge of recording the change.
function expected(text, tool, input) {
  const valid = x => typeof x === 'string' && x.length <= MAX_LENGTH
  const crlf = text.includes('\r\n') && !/[\r\n]/.test(text.replaceAll('\r\n',''))
  const local = x => crlf ? x.replace(/\r?\n/g,'\r\n') : x
  if (tool === 'Write') return valid(input.content) ? local(input.content) : null
  const {old_string, new_string, replace_all = false} = input
  if (!old_string || !valid(old_string) || !valid(new_string) || typeof replace_all !== 'boolean') return null
  const before = local(old_string), after = local(new_string)
  const first = text.indexOf(before)
  if (first < 0 || (!replace_all && text.indexOf(before,first + 1) >= 0)) return null
  const parts = text.split(before)
  if (text.length + (parts.length - 1) * (after.length - before.length) > MAX_LENGTH) return null
  return parts.join(after)
}

class Evidence {
  constructor(recorder) {
    this.recorder = recorder
    this.pending = new Map()
    this.seen = new Set()
  }

  clear() { this.pending.clear() }

  accept(event) {
    const r = this.recorder, s = r.session
    if (s?.state !== 'recording') {
      this.clear()
      return false
    }
    if (!event || typeof event.id !== 'string' || !event.id || event.id.length > 1024) return false
    const {name,tool,phase,input} = event
    const id = /^[a-f0-9]{64}$/.test(event.id) ? event.id : digest(event.id)
    const now = Date.now()
    for (const [key, p] of this.pending)
      if (p.segment !== s.segment || p.expires < now) this.pending.delete(key)
    const pre = this.pending.get(id)
    this.pending.delete(id)
    if (phase === 'pre' && this.seen.has(id)) return false
    if (this.seen.size >= 4096 && !this.seen.has(id)) return false
    this.seen.add(id)
    if (!r.names.includes(name) || !['Edit','Write'].includes(tool) || !input) return false
    if (phase !== 'pre' && phase !== 'post') return false
    const key = digest(JSON.stringify(tool === 'Edit'
      ? [tool, name, input.old_string, input.new_string, input.replace_all ?? false]
      : [tool, name, input.content]))
    const last = s.events.at(-1)
    if (phase === 'pre') {
      // Concurrent tools on the same file make either attribution ambiguous.
      for (const [other,p] of this.pending) {
        if (p.name === name) {
          this.pending.delete(other)
          return false
        }
      }
      const after = expected(last.files[name],tool,input)
      if (after === null || after === last.files[name]) return false
      const disk = r.read()
      if (r.names.some(n => disk[n] !== last.files[n])) return false
      this.pending.set(id,{name,key,after:digest(after),base:last.id,segment:s.segment,expires:now+TTL})
      return false
    }
    if (!pre || pre.key !== key || last.id > pre.base + 1) return false
    const base = s.events[pre.base]
    const matches = files => digest(files[name]) === pre.after &&
      r.names.every(n => n === name || files[n] === base.files[n])
    if (!matches(r.read())) return false
    // If the two ordinary polls already ran, reuse their checkpoint. Otherwise
    // ask the recorder to make one stable observation before the next tool.
    if (last === base) {
      r.poll()
      if (s.events.at(-1) === base) r.poll()
    }
    const point = s.events.at(-1)
    if (point.id !== pre.base+1 || point.segment !== pre.segment ||
        point.origin !== 'Unknown' || point.manualLabel || point.claude ||
        point.reason !== 'Saved change' || !matches(point.files)) return false
    point.origin = 'AI · Claude'
    point.claude = {tool,id}
    try { r.save() }
    catch (err) {
      point.origin = 'Unknown'
      delete point.claude
      throw err
    }
    return true
  }
}

module.exports = {Evidence}
