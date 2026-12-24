'use strict'
// Pure session and recovery logic. No file access or subprocesses here.
const minute = 60000
function begin(files, now = Date.now()) {
  return {start: now, last: now, state: 'recording', paused: 0, idle: 0, segment: 0,
    events: [{id: 0, at: now, reason:'Baseline', segment:0, origin:'Unknown', files:{...files}, changed:[]}]}
}
function times(s, now = Date.now()) {
  const end = s.end ?? now
  const elapsed = Math.max(0, end - s.start)
  const paused = s.paused + (s.state === 'paused' ? end - s.pauseAt : 0)
  const idle = s.idle + (s.state === 'recording' ? Math.max(0,end-s.last-5*minute) : 0)
  return {elapsed, paused, idle, active:elapsed - paused - idle}
}
function activity(s, now=Date.now()) {
  if(s.state !== 'recording') return
  s.idle += Math.max(0,now-s.last-5*minute)
  s.last = now
}
function pause(s, now=Date.now()) {
  if(s.state !== 'recording') return
  activity(s,now); s.pauseAt=now; s.state='paused'
}
function stop(s, now=Date.now()) {
  if(s.state === 'stopped') return
  if(s.state === 'paused') s.paused += now - s.pauseAt
  else activity(s,now)
  s.end=now; s.state='stopped'
}
function capture(s, files, reason, now=Date.now(), force=false) {
  if(s.state !== 'recording') return
  const prev = s.events.at(-1).files
  const changed = Object.keys(files).filter(f => files[f] !== prev[f])
  if(!changed.length && !force) return
  const e={id:s.events.length,at:now,reason,segment:s.segment,origin:'Unknown',
    files:{...files},changed:reason==='Resume baseline'?[]:changed}
  s.events.push(e)
  return e
}
function resume(s, files, now=Date.now()) {
  if(s.state !== 'paused') return
  s.paused+=now-s.pauseAt; s.last=now; s.state='recording'; s.segment++
  return capture(s,files,'Resume baseline',now,true)
}
function isTest(f) { return /^test_.*\.py$/.test(f) }
function safeName(f) {
  return /^[A-Za-z_][A-Za-z0-9_]*\.py$/.test(f) && f!=='__init__.py'
}
module.exports={begin,times,activity,pause,resume,stop,capture,safeName,isTest}
