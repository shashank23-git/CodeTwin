'use strict'
// Only consider edits to simple statements in named, top-level functions.
// Project code is never imported here. Unknown syntax cannot become a patch.
const {isNodeTest} = require('./node-files')
const MAX_OPTIONS = 8

// Keep offsets intact. Regular expressions and template strings can contain
// executable-looking text, so decline files that need a more complete parser.
function mask(source,jsx) {
  // Keep the offsets of ordinary statements inside React components, but
  // never turn a rendered element into a candidate. Only hide simple,
  // single-line returns with an unambiguous end tag or self-closing tag.
  if (jsx) source = source.replace(/[^\r\n]+/g, line=>{
    if (line.length > 2048) return line
    const tag = line.match(/^\s*return\s+<([A-Za-z][\w.]*)\b/)
    if (tag) {
      const tail = line.trimEnd().replace(/;$/, '').trimEnd()
      if (tail.endsWith('</'+tag[1]+'>') || tail.endsWith('/>'))
        return '#'.repeat(line.length)
    }
    // Hide delimiters of simple destructured props in the declaration header.
    return line.replace(/(\(\s*)\{([\w$,\s]+)\}(\s*(?::\s*[\w$]+\s*)?\))/g,'$1_$2_$3')
  })
  const tokens = /\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|\/\*|"(?:\\[^\r\n]|[^"\\\r\n])*"|'(?:\\[^\r\n]|[^'\\\r\n])*'|["'/\x60]/g
  let invalid = false
  const result = source.replace(tokens, (raw, offset) => {
    if (raw === '/*') invalid = true
    if (raw.length === 1) {
      if (raw !== '/' || !/[\w$)\]]\s*$/.test(source.slice(Math.max(0,offset-32),offset)) ||
          /\b(?:return|throw|case)\s*$/.test(source.slice(Math.max(0,offset-32),offset))) invalid = true
      return raw
    }
    return raw.startsWith('/') ? raw.replace(/[^\r\n]/g,' ') : '#'.repeat(raw.length)
  })
  if (!invalid && !/[\u2028\u2029]/.test(result)) return result
}

function declarations(source,jsx) {
  const code = mask(source,jsx)
  const functions = new Map()
  if (!code) return functions
  let start = 0, depth = 0, line = 0, fn
  function record(name, header) {
    const item = {header, rows:new Map()}
    functions.set(name,functions.has(name) ? null : item)
    return item
  }
  function statement(entry, from, to, arrow = false) {
    const raw = code.slice(from,to)
    const text = raw.trim()
    // Reject comma-separated declarations and expression sequences so that
    // restoring one binding cannot silently overwrite another binding.
    if (!text || text.length > 2048 || /[\r\n,]|=>/.test(text)) return
    const at = from + raw.length - raw.trimStart().length
    const prefix = arrow ? '' : text.match(/^(?:return\s+|(?:(?:const|let|var)\s+)?[A-Za-z_$][\w$]*(?:\s*:\s*[\w$]+)?\s*=(?![=>])\s*)/)?.[0]
    if (prefix === undefined || prefix.length === text.length) return
    const key = arrow ? 'arrow' : prefix.trim()
    const value = source.slice(at,at+text.length)
    if (value.slice(0,prefix.length) !== prefix) return
    entry.rows.set(key,entry.rows.has(key) ? null : {at,line,text:value,prefix})
  }
  function header(from,to,block) {
    if (to-from > 2048) return
    const raw = code.slice(from,to)
    const text = raw.trim()
    if (!text) return
    if (block) {
      const named = text.match(/^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([\w$]+)\s*\([^(){}]*\)(?:\s*:\s*[\w$]+)?$/)
      if (named) return record(named[1],source.slice(from,to).trim())
      const common = text.match(/^(?:module\.)?exports\.([\w$]+)\s*=\s*(?:async\s+)?function\s*\([^(){}]*\)$/)
      if (common) return record(common[1],source.slice(from,to).trim())
    }
    const arrow = text.match(/^(?:(?:export\s+)?(?:const|let|var)\s+|(?:module\.)?exports\.)([\w$]+)\s*=\s*(?:async\s+)?(?:\([^(){}]*\)|[\w$]+)(?:\s*:\s*[\w$]+)?\s*=>\s*/)
    if (!arrow) return
    const body = from + raw.length - raw.trimStart().length + arrow[0].length
    const entry = record(arrow[1],source.slice(from,body).trim())
    if (block) return arrow[0] === text ? entry : undefined
    // A newline in an expression-bodied arrow can be a continuation.
    if (code[to] === '\n' && !/^\s*(?:(?:export|function|const|let|var|module|exports)\b|$)/.test(code.slice(to+1))) return
    statement(entry,body,to,true)
  }

  for (const match of code.matchAll(/[{};\n]/g)) {
    const token = match[0], i = match.index
    if (token === '{') {
      if (depth === 0) fn = header(start,i,true)
      else if (fn) { fn.rows.clear(); fn = undefined }
      depth++
    } else if (token === '}') {
      if (--depth < 0) return new Map()
      if (depth === 0 && fn) statement(fn,start,i)
      fn = undefined
    } else if (token === '\n') {
      if (depth === 0) header(start,i,false)
      line++
      if (depth) continue
    } else if (depth === 0) header(start,i,false)
    else if (depth === 1 && fn) statement(fn,start,i)
    start = i+1
  }
  if (depth) return new Map()
  header(start,code.length,false)
  return functions
}

function replay(skip, row) {
  if (row.text === skip.after) return skip.before
  const before = skip.before.slice(row.prefix.length), after = skip.after.slice(row.prefix.length)
  const comparison = /^([\w$]+)\s*(>=|<=|===?|!==?|>|<)\s*([\w$]+)(\s*\?.*)?$/
  const a = before.match(comparison), b = after.match(comparison)
  if (!a || !b || a[1] !== b[1] || a[4] !== b[4]) return
  const expr = row.text.slice(row.prefix.length)
  if (!expr.endsWith(after)) return
  const guard = expr.slice(0,-after.length)
  if (/^[A-Za-z_$][\w$]*\s*\|\|\s*$/.test(guard)) return row.prefix + guard + before
}

function planNode(history,end) {
  if (!history[end] || end < 1) throw Error('Missing JavaScript or TypeScript regression checkpoint.')
  const options = []
  const event = history[end], prior = history[end-1].files
  for (const [name,source] of Object.entries(event.files)) {
    if (isNodeTest(name) || prior[name] === source) continue
    const jsx = /\.[jt]sx$/.test(name)
    const left = declarations(prior[name],jsx), right = declarations(source,jsx)
    const candidates = []
    for (const [fn,next] of right) {
      const previous = left.get(fn)
      if (!previous || !next || previous.header !== next.header) continue
      for (const [key,row] of next.rows) {
        const old = previous.rows.get(key)
        if (!old || !row || old.prefix !== row.prefix || old.text === row.text) continue
        if (options.length + candidates.length >= MAX_OPTIONS)
          throw Error('More than eight statement edits. Choose a closer baseline.')
        const skip = {name,id:event.id,line:row.line,function:fn,before:old.text,after:row.text}
        candidates.push({skip,key,header:next.header,row,replacement:old.text})
      }
    }
    if (!candidates.length) continue
    // A lost, ambiguous or overwritten target stays lost even if its text
    // happens to reappear in a later checkpoint.
    for (let i=end+1; i<history.length; i++) {
      const text = history[i].files[name]
      if (text === history[i-1].files[name]) continue
      const current = declarations(text,jsx)
      for (const c of candidates) {
        if (c.conflict) continue
        const fn = current.get(c.skip.function)
        const row = fn?.rows.get(c.key)
        const replacement = row && fn.header === c.header && row.prefix === c.row.prefix && replay(c.skip,row)
        if (!replacement || (c.row.text !== c.skip.after && row.text !== c.row.text))
          c.conflict = 'Later edit changed the target at #' + history[i].id
        else Object.assign(c,{row,replacement})
      }
    }
    const live = history.at(-1).files[name]
    for (const {skip,row,replacement,conflict} of candidates) {
      if (conflict) options.push({skip,conflict})
      else options.push({skip,text:live.slice(0,row.at)+replacement+live.slice(row.at+row.text.length)})
    }
  }
  return options
}

module.exports = {planNode}
