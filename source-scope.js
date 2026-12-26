'use strict'
// Bounded lexical review for ordinary Java, JavaScript and TypeScript files.
// Nothing from the project is imported, compiled or executed.
const ident = /^[a-zA-Z_$][a-zA-Z0-9_$]*$/
const open = new Set(['(', '[', '{'])
const close = new Map([[')', '('], [']', '['], ['}', '{']])
const controls = new Set(['if', 'while', 'switch', 'catch', 'for', 'with', 'synchronized'])
const classes = new Set(['class', 'interface', 'record', 'enum'])
const bindings = new Set(['const', 'let', 'var'])

function tokenize(source, java) {
  const tokens = [], stack = []
  let i = 0, line = 1
  while (i < source.length) {
    const start = i, first = source[i++], next = source[i]
    if (first === '\n') { line++; continue }
    if (/\s/.test(first)) continue
    if (first === '/' && next === '/') {
      while (i < source.length && source[i] !== '\n') i++
      continue
    }
    if (first === '/' && next === '*') {
      const end = source.indexOf('*/', i + 1)
      if (end < 0) return null
      while (i < end + 2) if (source[i++] === '\n') line++
      continue
    }
    const t = {start, line, value:first}
    if (first === '"' || first === "'" || first === '`') {
      if (java && source.startsWith('"""', start)) return null
      while (i < source.length && source[i] !== first) {
        if (source[i] === '\\') i++
        else if (source[i] === '\n' && first !== '`') return null
        if (source[i++] === '\n') line++
      }
      if (i >= source.length) return null
      i++
    } else if (/[\w$]/.test(first)) {
      while (i < source.length && /[\w$]/.test(source[i])) i++
      t.value = source.slice(start, i)
    } else if (first === '=' && next === '>') {
      t.value = '=>'
      i++
    } else if (!java && first === '/' && source[start-1] !== '<' &&
               (!/[\w$)\]"'`]/.test(tokens.at(-1)?.value || '') ||
                ['return', 'throw', 'case'].includes(tokens.at(-1)?.value))) {
      // A regular expression may contain apparent delimiters or declarations.
      return null
    } else if (open.has(first)) {
      stack.push(tokens.length)
    } else if (close.has(first)) {
      const pair = stack.pop()
      if (tokens[pair]?.value !== close.get(first)) return null
      tokens[pair].end = tokens.length
    }
    t.stop = i
    tokens.push(t)
  }
  return stack.length ? null : tokens
}

function inspect(source, java) {
  const tokens = tokenize(source, java)
  if (!tokens) return null
  const value = i => tokens[i]?.value
  const definitions = new Map(), declarations = new Set(), outside = []
  let begin = 0, rest = 0, classEnd = -1
  function save(nameIndex, last) {
    const name = value(nameIndex)
    if (!ident.test(name) || name.length > 128 || definitions.has(name)) return false
    const start = tokens[begin].start
    outside.push(source.slice(rest, start).trim())
    rest = tokens[last].stop
    declarations.add(nameIndex)
    definitions.set(name, source.slice(start, rest))
    return true
  }

  // Skip balanced expressions and method bodies. Only enter a top-level class.
  let isClass = false, binding = -1, method = -1, assigned = false
  for (let i = 0; i < tokens.length; i++) {
    const v = value(i)
    if (!java && i > begin && tokens[i].line > tokens[i-1].line &&
        (bindings.has(v) || ['export','import','function','class'].includes(v))) begin = i
    if (i === begin) {
      isClass = assigned = false
      binding = method = -1
    }
    if (v === ';' || i === classEnd) { begin = i + 1; continue }
    if (classes.has(v) && value(i-1) !== '.') isClass = true
    if (bindings.has(v) && i+1 < tokens.length) binding = i+1
    if (v === '=') assigned = true
    if (v === '(' && i > begin && ident.test(value(i-1)) && !controls.has(value(i-1)))
      method = i-1
    if (!java && v === '=>' && assigned && binding >= 0) {
      let last = i+1
      if (!tokens[last]) return null
      if (value(last) === '{') last = tokens[last].end
      else {
        // One expression, terminated by a semicolon, a line break or EOF.
        while (last < tokens.length) {
          if (value(last) === ',') return null
          last = tokens[last].end ?? last
          if (!tokens[last+1] || [';', '}'].includes(value(last+1)) ||
              tokens[last+1].line > tokens[last].line) break
          last++
        }
      }
      if (value(last+1) === ';') last++
      if (!save(binding, last)) return null
      i = last
      begin = i+1
    } else if (v === '{') {
      if (isClass && i > classEnd) classEnd = tokens[i].end
      else {
        if (method >= 0 && !assigned && !isClass && !save(method, tokens[i].end)) return null
        i = tokens[i].end
      }
      begin = i+1
    } else if (tokens[i].end !== undefined) i = tokens[i].end
  }
  outside.push(source.slice(rest).trim())
  const calls = []
  for (let i = 1; i < tokens.length; i++) {
    if (value(i) === '(' && !declarations.has(i-1) && ident.test(value(i-1)) &&
        !controls.has(value(i-1))) calls.push(tokens[i-1])
  }
  return {definitions, rest:outside.filter(Boolean).join('\n'), calls}
}

function reviewSource(before, after, scope = '') {
  const [allowed, fn] = scope.split(':')
  const lines = [], changes = new Map(), current = new Map()
  const names = [...new Set([...Object.keys(before), ...Object.keys(after)])].sort()
  function report(action, file, name = '') {
    const target = name ? file + ':' + name : file
    const outside = scope && (file !== allowed || (fn && name !== fn))
    lines.push(action + ' · ' + target + (outside ? ' · Outside scope' : ''))
    if (name) {
      const key = (file.endsWith('.java') ? 'java:' : 'js:') + name
      changes.set(key, changes.has(key) ? null : target)
    }
  }
  for (const file of names) {
    const java = file.endsWith('.java')
    const b = inspect(after[file] ?? '', java)
    if (b) current.set(file, b.calls)
    if (before[file] === after[file]) continue
    const a = inspect(before[file] ?? '', java)
    if (!a || !b) {
      if (allowed === file && fn)
        lines.push('Review incomplete · ' + file + ' changed · Cannot verify function scope')
      else report('Review incomplete · File changed, function unclear', file)
      continue
    }
    const count = lines.length
    for (const name of new Set([...a.definitions.keys(), ...b.definitions.keys()])) {
      const old = a.definitions.get(name), now = b.definitions.get(name)
      if (old !== now) report(!old ? 'Added' : !now ? 'Removed' : 'Changed', file, name)
    }
    if (a.rest !== b.rest || count === lines.length) report('Module or text changed', file)
  }
  if (!lines.length) return {lines:['No edits between these checkpoints.']}
  let callers = 0
  for (const [file, calls] of current) {
    for (const call of calls) {
      const target = changes.get((file.endsWith('.java') ? 'java:' : 'js:') + call.value)
      if (!target || target.startsWith(file + ':')) continue
      if (++callers <= 40) lines.push('Possible caller · ' + file + ':' + call.line + ' → ' + target)
    }
  }
  if (callers > 40) lines.push('Additional possible callers omitted.')
  lines.push('Static review only. Calls are matched by name. Complex syntax may require manual review.')
  return {lines}
}

module.exports = {reviewSource}
