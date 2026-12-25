'use strict'
// Recorder and review inputs. The executable Python worker keeps its own allowlist.
const core = require('./core')

function safeName(name) {
  if (typeof name !== 'string' || name.length > 255 ||
      /^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])\./i.test(name)) return false
  return core.safeName(name) ||
    /^[\w$][\w$-]*(?:\.[\w$-]+)*\.(?:java|js|ts)$/.test(name)
}

function checkedScope(value, names) {
  const scope = value.trim()
  if (!scope) return ''
  const [name, member, ...extra] = scope.split(':')
  const validMember = core.safeName(name) ? /^[a-zA-Z_]\w*$/ : /^[a-zA-Z_$][\w$]*$/
  if (!names.includes(name) || extra.length || (member !== undefined && !validMember.test(member)))
    throw Error('Choose a tracked file, a file and function such as Pricing.java:discount, or leave the scope blank.')
  return scope
}

module.exports = {safeName, checkedScope}
