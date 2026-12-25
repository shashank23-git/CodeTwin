'use strict'
// A synchronous Claude Code command hook. Project code is never imported here.
const crypto = require('node:crypto')
const fs = require('node:fs')
const net = require('node:net')
const path = require('node:path')
const {safeName} = require('../../source-files')

const limit = 2 * 1024 * 1024
const hash = text => crypto.createHash('sha256').update(text).digest('hex')
const fileKey = name => hash(process.platform === 'win32' ? path.resolve(name).toLowerCase() : path.resolve(name))
const mac = (secret, text) => crypto.createHmac('sha256', secret).update(text).digest('hex')
const text = s => typeof s === 'string' && Buffer.byteLength(s) <= 128 * 1024

// Project the same allowlisted shape again on the desktop side of the pipe.
function sanitize({phase, id, name, tool, input}) {
  if (!['pre','post','failed'].includes(phase) || !['Write','Edit'].includes(tool) ||
      typeof id !== 'string' || !/^[a-f0-9]{64}$/.test(id) || typeof name !== 'string' ||
      !safeName(name) || !input || typeof input !== 'object') return
  const event = {phase, id, name, tool, input:{}}
  if (phase === 'failed') return event
  if (tool === 'Write') {
    if (!text(input.content)) return
    event.input = {content:input.content}
  } else {
    const {old_string, new_string, replace_all = false} = input
    if (!text(old_string) || !old_string || !text(new_string) || typeof replace_all !== 'boolean') return
    event.input = {old_string, new_string, replace_all}
  }
  return event
}

function select(raw, config) {
  const {session_id, tool_use_id, hook_event_name, tool_input, tool_name} = raw
  const phase = {PreToolUse:'pre', PostToolUse:'post', PostToolUseFailure:'failed'}[hook_event_name]
  const file = tool_input?.file_path
  if (!phase || !text(session_id) || !session_id || !text(tool_use_id) || !tool_use_id ||
      !text(file) || !path.isAbsolute(file)) return
  const name = config.files[fileKey(file)]
  if (!name) return
  if (phase !== 'failed') {
    const st = fs.lstatSync(file)
    if (!st.isFile() || st.nlink !== 1 || st.size > 128 * 1024) return
  }
  const id = hash(JSON.stringify([session_id, tool_use_id]))
  return sanitize({phase, id, name, tool:tool_name, input:tool_input})
}

function deliver(event, config) {
  const payload = JSON.stringify(event)
  if (Buffer.byteLength(payload) + 66 > limit) return
  const nonce = crypto.randomBytes(32).toString('hex')
  const socket = net.createConnection({path:config.endpoint})
  socket.on('error', () => socket.destroy())
  socket.once('connect', () => socket.write(nonce + '\n'))
  // Refuse to reveal an edit to a stale or impersonated endpoint.
  let answer = ''
  socket.on('data', chunk => {
    answer += chunk.toString('ascii')
    if (answer.length < 65) return
    if (answer !== mac(config.secret, 'server:' + nonce) + '\n') return socket.destroy()
    socket.removeAllListeners('data')
    socket.resume()
    socket.write(mac(config.secret, nonce + payload) + ' ' + payload + '\n')
    // Keep the hook alive until the recorder has handled the event and closed the pipe.
  })
}

if (require.main === module) {
  // Never block or modify Claude's tool decision if the desktop is unavailable.
  setTimeout(() => process.exit(0), 2800).unref()
  let size = 0
  const chunks = []
  process.stdin.on('error', () => process.exit(0))
  process.stdin.on('data', chunk => {
    size += chunk.length
    if (size <= limit) chunks.push(chunk)
  })
  process.stdin.on('end', () => {
    try {
      if (!size || size > limit) return
      const config = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
      const event = select(JSON.parse(Buffer.concat(chunks).toString('utf8')), config)
      if (event) deliver(event, config)
    } catch { /* Missing session, malformed input or interrupted file write. */ }
  })
}

module.exports = {fileKey, mac, limit, sanitize}
