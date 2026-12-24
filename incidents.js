'use strict'

// Only complete runs can establish a pass for a test absent from the failure list.
function confirmed(run) {
  if (!Number.isFinite(run?.at) || !Number.isSafeInteger(run.checkpoint) || run.checkpoint < 0) return false
  const { tests, failed, status } = run
  if (!Array.isArray(tests) || !Array.isArray(failed) || !tests.length) return false
  if (status !== (failed.length ? 'fail' : 'pass')) return false
  if (run.skipped?.length || run.unknown?.length) return false
  const ids = new Set(tests)
  return ids.size === tests.length && tests.every(id => typeof id === 'string' && id.trim()) &&
    new Set(failed).size === failed.length && failed.every(id => ids.has(id))
}

function summarize(sessions) {
  const runs = []
  for (const session of sessions) {
    if (!Number.isFinite(session?.start) || !Array.isArray(session.runs)) continue
    for (const run of session.runs) {
      if (confirmed(run)) runs.push({ start: session.start, run })
    }
  }
  // Saved sessions can arrive newest first and their run times can overlap.
  runs.sort((a, b) => a.run.at - b.run.at || a.start - b.start || a.run.checkpoint - b.run.checkpoint)

  const incidents = []
  const open = new Map()
  for (const { start, run } of runs) {
    const { checkpoint, at } = run
    const failed = new Set(run.failed)
    for (const test of run.tests) {
      let incident = open.get(test)
      if (failed.has(test)) {
        if (!incident) {
          incident = { test, attempts: [], resolved: null }
          incidents.push(incident)
          open.set(test, incident)
        }
        incident.attempts.push({ start, checkpoint, at })
      } else if (incident) {
        incident.resolved = { start, checkpoint, at }
        open.delete(test)
      }
    }
  }
  return incidents
}

module.exports = { summarize }
