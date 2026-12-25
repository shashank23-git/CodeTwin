'use strict'
// Replay one statement in a flat Java class. Reuse the final source byte for
// byte outside that statement, after checking its identity at every save.
const {isJavaTest} = require('./java-files')
const MAX_OPTIONS = 8

// Preserve source offsets while hiding delimiters in comments and literals.
// Java processes Unicode escapes before tokenization, so decline those files.
function mask(source) {
  if (/\\u|"""/.test(source)) return null
  const token = /\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:\\[^\r\n]|[^"\\\r\n])*"|'(?:\\[^\r\n]|[^'\\\r\n])*'|\/\*|["']/g
  let invalid = false
  const result = source.replace(token, raw => {
    if (raw.length === 1 || raw === '/*') invalid = true
    return raw[0] === '/' ? raw.replace(/[^\r\n]/g,' ') : '#'.repeat(raw.length)
  })
  return invalid ? null : result
}

// Use one class and unique, non-overloaded method names. Nested blocks,
// multiline expressions and unrecognised statements are never patch sites.
function methods(source) {
  const code = mask(source)
  const map = new Map()
  if (code === null) return map
  let depth = 0, start = 0, method, rows, line = 0, className
  for (const match of code.matchAll(/[{};\n]/g)) {
    const token = match[0], i = match.index
    if (token === '\n') { line++; continue }
    if (token === '{') {
      const header = code.slice(start,i).trim()
      if (depth === 0) {
        const found = header.match(/\bclass\s+([\w$]+)/)
        if (className || !found) return new Map()
        className = found[1]
      } else if (depth === 1) {
        const found = header.length <= 2048 &&
          header.match(/([\w$]+)\s*\([^()]*\)\s*(?:throws\s+[\w$.,\s]+)?$/)
        method = found && !header.includes('=') && found[1]
        rows = []
        if (method) {
          const entry = {className, header, rows}
          map.set(method, map.has(method) ? null : entry)
        }
      } else if (method) map.set(method, null)
      depth++
    } else if (token === '}') {
      if (--depth < 0) return new Map()
    } else if (method && depth === 2) {
      const stmt = code.slice(start,i+1).trimStart()
      const offset = i + 1 - stmt.length
      const prefix = stmt.match(/^(?:return\s+|(?:(?:final\s+)?[\w$]+\s+)?[\w$]+\s*=(?!=)\s*)/)
      if (!prefix || /[\r\n]/.test(stmt) || stmt.length > 2048) rows.push(null)
      else {
        const text = source.slice(offset,i+1)
        rows.push({line, offset, text, prefix:text.slice(0,prefix[0].length)})
      }
    }
    start = i+1
  }
  if (depth !== 0) return new Map()
  for (const entry of map.values()) {
    if (!entry) continue
    const counts = new Map()
    for (const row of entry.rows)
      if (row) counts.set(row.text,(counts.get(row.text) || 0) + 1)
    // An identical assignment at two sites could be moved or swapped later.
    entry.rows = entry.rows.map(row => row && counts.get(row.text) === 1 ? row : null)
  }
  return map
}

// A later membership flag may guard the suspect comparison. Match the
// complete original expression exactly and retain the new guard verbatim.
function replay(skip, current, prefix) {
  if (current.text === skip.after) return skip.before
  const comparison = /^([\w$]+)\s*(>=|<=|==|!=|>|<)\s*([\w$]+)(\s*\?[^;]*;|;)$/
  const before = skip.before.slice(prefix.length), after = skip.after.slice(prefix.length)
  const a = before.match(comparison), b = after.match(comparison)
  if (!a || !b || a[1] !== b[1] || a[4] !== b[4] || current.prefix !== prefix) return
  const expr = current.text.slice(prefix.length)
  if (!expr.endsWith(after)) return
  const guard = expr.slice(0,-after.length)
  if (/^[A-Za-z_$][\w$]*\s*\|\|\s*$/.test(guard)) return prefix + guard + before
}

function planJava(history,end) {
  if (!history[end] || end < 1) throw Error('Missing Java regression checkpoint.')
  const options = []
  const event = history[end], prior = history[end-1].files
  for (const [name, source] of Object.entries(event.files)) {
    if (isJavaTest(name) || source === prior[name]) continue
    const left = methods(prior[name]), right = methods(source)
    const candidates = []
    for (const [fn, next] of right) {
      const prev = left.get(fn)
      if (!prev || !next || prev.className !== next.className ||
          prev.header !== next.header || prev.rows.length !== next.rows.length) continue
      for (const [slot, row] of next.rows.entries()) {
        const old = prev.rows[slot]
        if (!old || !row || old.text === row.text || old.prefix !== row.prefix) continue
        if (options.length + candidates.length >= MAX_OPTIONS)
          throw Error('More than eight Java changes. Choose a closer baseline.')
        const skip = {name, id:event.id, line:row.line, function:fn, before:old.text, after:row.text}
        candidates.push({skip, slot, next, row, replacement:old.text})
      }
    }
    if (!candidates.length) continue
    for (let i=end+1; i<history.length; i++) {
      const text = history[i].files[name]
      if (text === history[i-1].files[name]) continue
      const live = methods(text)
      for (const c of candidates) {
        if (c.conflict) continue
        const method = live.get(c.skip.function)
        const row = method?.rows[c.slot]
        const replacement = row && method.className === c.next.className &&
          method.rows.length === c.next.rows.length && replay(c.skip,row,c.row.prefix)
        // Never resume tracking a lost or overwritten expression even if
        // a later edit happens to contain the original text again.
        if (!replacement || (c.row.text !== c.skip.after && c.row.text !== row.text))
          c.conflict = 'Later edit changed the target at #' + history[i].id
        else Object.assign(c, {row, replacement})
      }
    }
    const live = history.at(-1).files[name]
    for (const {skip,row,replacement,conflict} of candidates) {
      if (conflict) options.push({skip,conflict})
      else options.push({skip,text:live.slice(0,row.offset)+replacement+live.slice(row.offset+row.text.length)})
    }
  }
  return options
}

module.exports = {planJava}
