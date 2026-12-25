'use strict'
// Session-scoped Claude Code bridge. No HTTP server or global Claude settings.
const fs = require('node:fs')
const net = require('node:net')
const os = require('node:os')
const path = require('node:path')
const {randomBytes, timingSafeEqual} = require('node:crypto')
const {safeName} = require('../../source-files')
const {fileKey, mac, limit, sanitize} = require('./claude-hook')

async function connect(storageDir, root, names, onEvent) {
  if (!Array.isArray(names) || !names.length || names.some(n => typeof n !== 'string' || !safeName(n)))
    throw Error('Select source files before linking Claude Code.')
  const project = fs.realpathSync(root)
  const storage = path.resolve(storageDir)
  let parent = storage
  while (!fs.existsSync(parent)) {
    const next = path.dirname(parent)
    if (next === parent) throw Error('Claude connection storage unavailable.')
    parent = next
  }
  const resolved = path.resolve(fs.realpathSync(parent), path.relative(parent,storage))
  const rel = path.relative(project,resolved)
  if (!path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + path.sep))
    throw Error('Claude connection data must be outside the project.')
  fs.mkdirSync(storage, {recursive:true, mode:0o700})
  const dir = fs.mkdtempSync(path.join(storage,'claude-'))
  const settings = path.join(dir,'settings.json')
  const config = path.join(dir,'channel.json')
  const secret = randomBytes(32).toString('hex')
  const files = Object.fromEntries(names.map(n => [fileKey(path.join(project,n)),n]))
  const selected = new Set(names)
  const sockets = new Set()
  let socketDir, endpoint, closed = false
  const server = net.createServer(socket => {
    sockets.add(socket)
    const timer = setTimeout(() => socket.destroy(), 2500)
    socket.on('error', () => socket.destroy())
    socket.once('close', () => { clearTimeout(timer); sockets.delete(socket) })
    let nonce, size = 0
    const pieces = []
    socket.on('data', chunk => {
      try {
        size += chunk.length
        if (closed || size > (nonce ? limit : 65)) return socket.destroy()
        pieces.push(chunk)
        if (chunk[chunk.length-1] !== 10) return
        const line = Buffer.concat(pieces).toString('utf8').slice(0,-1)
        size = pieces.length = 0
        if (!nonce) {
          if (!/^[a-f0-9]{64}$/.test(line)) return socket.destroy()
          nonce = line
          socket.write(mac(secret, 'server:' + nonce) + '\n')
          return
        }
        socket.removeAllListeners('data')
        const payload = line.slice(65)
        if (line[64] !== ' ' || !timingSafeEqual(Buffer.from(line.slice(0,64)), Buffer.from(mac(secret,nonce+payload))))
          return socket.destroy()
        const event = sanitize(JSON.parse(payload))
        if (event && selected.has(event.name)) onEvent(event)
        socket.end()
      } catch { socket.destroy() }
    })
  })
  server.maxConnections = 12
  function close() {
    if (closed) return
    closed = true
    for (const socket of sockets) socket.destroy()
    if (server.listening) server.close()
    for (const file of [settings,config]) {
      try { fs.unlinkSync(file) } catch {}
    }
    if (socketDir) {
      try { fs.rmdirSync(socketDir) } catch {}
    }
    try { fs.rmdirSync(dir) } catch {}
  }
  try {
    if (process.platform === 'win32') {
      endpoint = '\\\\.\\pipe\\codetwin-' + randomBytes(24).toString('hex')
    } else {
      // Keep Unix socket paths below the short platform limit.
      socketDir = fs.mkdtempSync(path.join(os.tmpdir().length > 75 ? '/tmp' : os.tmpdir(),'ct-'))
      endpoint = path.join(socketDir,'ipc')
    }
    await new Promise((resolve,reject) => {
      server.once('error',reject)
      server.listen(endpoint,resolve)
    })
    const command = {type:'command', command:process.execPath,
      args:[path.join(__dirname,'claude-hook.js'),config], timeout:5}
    const hooks = {}
    for (const phase of ['PreToolUse','PostToolUse','PostToolUseFailure'])
      hooks[phase] = [{matcher:'^(Edit|Write)$', hooks:[command]}]
    const options = {flag:'wx',mode:0o600}
    fs.writeFileSync(config,JSON.stringify({endpoint,secret,files}),options)
    fs.writeFileSync(settings,JSON.stringify({hooks},null,2),options)
    return {settings,close}
  } catch (e) {
    close()
    throw e
  }
}

module.exports = {connect}
