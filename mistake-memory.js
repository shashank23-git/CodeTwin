'use strict'

const {createHash}=require('node:crypto')

// Use a closed vocabulary. A shared task name, wrong answer or timeout by
// itself says nothing about whether two attempts made the same mistake.
const pair='reusing one index for both positions'
const lost='dropping the target from the search interval'
const stalled='leaving the search bounds unchanged'
const warnings=new Map([
  ['backtracking/may change an already saved path','changing a path after saving it'],
  ['monotonic_queue/may keep an expired index at the front','keeping expired indices in the queue'],
  ['greedy/may lose a reachable index','forgetting a previously reachable index'],
  ['heap/may remove the last item instead of the minimum','discarding the last item instead of the heap minimum'],
  ['prefix_sum/may count an empty subarray','counting the current prefix as a previous one'],
  ['prefix_sum/may miss a subarray starting at index zero','missing a subarray that starts at index zero'],
  ['sliding_window/may advance before removing the outgoing value','moving the left edge before removing the outgoing value'],
  ['recursion/may recurse before checking its base case','calling the function before checking the base case'],
  ['dynamic_programming/may read the final cell as a previous term','reading a previous term through a negative index'],
  ['dynamic_programming/may write past the end of the table','writing beyond the allocated table'],
  ['pair_search/may reuse one index',pair],
  ['binary_search/may discard the target on ascending data',lost],
  ['binary_search/may stall',stalled],
  ['sliding_window/may remove the incoming value while shrinking','removing the incoming value when shrinking a window'],
  ['two_pointers/may move an endpoint outward','moving a pointer out of the interval'],
  ['stack/may read an empty stack','reading from an empty stack'],
  ['recursion/may repeat the same input','calling a function again with unchanged input'],
  ['recursion/may move away from its base case','moving away from the base case'],
  ['dynamic_programming/may overwrite a previous term','overwriting a previous term too early'],
  ['dynamic_programming/may update multiple rows at once','sharing a row across table entries'],
  ['linked_list/may read past the last node','reading past the last node'],
  ['linked_list/may report a cycle on a straight list','reporting a cycle on a straight list'],
  ['linked_list/may skip the rest of the list','losing the remaining links'],
  ['binary_tree/may revisit the current node','revisiting the current tree node'],
  ['binary_tree/may visit the left child twice','visiting the same child twice'],
  ['binary_tree/may visit the right child twice','visiting the same child twice'],
  ['dfs/may explore the current node again','exploring the current node again'],
  ['dfs/may revisit a node before marking it','visiting a node again before marking it']
])
for (const pattern of ['bfs','dfs']) {
  warnings.set(pattern+'/may skip an unseen neighbor','skipping an unseen neighbor at the visited check')
  warnings.set(pattern+'/may put the current node back','exploring the current node again')
  warnings.set(pattern+'/may visit the same neighbor twice','marking the wrong node on discovery')
  warnings.set(pattern+'/may keep revisiting a cycle','leaving a cycle unmarked')
}

function concept(task,result) {
  const {category,passed,evidence}=result
  if (category==='pattern_review' && passed===undefined)
    return warnings.get(result.pattern+'/'+result.issue)
  if (passed!==false) return
  if (task==='two_sum' && category==='reused_index') return pair
  // These categories have broader meanings unless the worker actually
  // observed the bounds at the relevant line.
  if (task!=='binary_search' || !Number.isInteger(evidence?.line) || evidence.line<1) return
  if (category==='timeout' && evidence.before && evidence.before===evidence.after) return stalled
  if (['search_interval','search_boundary','zero_target'].includes(category) &&
      evidence.before && evidence.after && evidence.before!==evidence.after) return lost
}

function identity(task,symbol) {
  // Treat aliases, class wrappers, mode changes and file copies as retries.
  const fn=typeof symbol==='string' ? symbol.replace(/^Solution\./,'') : undefined
  if (task==='two_sum' || fn==='twoSum' || fn==='two_sum') return 'two_sum'
  if (task==='binary_search' || fn==='binarySearch' || fn==='binary_search') return 'binary_search'
  if (!fn || fn.length>64) return
  return createHash('sha256').update(fn).digest('hex')
}

// One instance per recording. Store only opaque problem IDs and fixed
// concepts. Do not write exercise details into saved sessions.
class MistakeMemory {
  #seen=new Map()

  observe(name,task,result) {
    const problem=result.detected || task
    const issue=concept(problem,result)
    if (!issue) return
    const id=identity(problem,result.symbol)
    if (!id) return
    const seen=this.#seen.get(issue) || new Set()
    if (seen.has(id)) return
    if (seen.size>=32) seen.delete(seen.values().next().value)
    seen.add(id)
    this.#seen.set(issue,seen)
    if (seen.size>1) return 'Earlier in this recording, another function also raised a warning about '+issue+'.'
  }
}

module.exports={MistakeMemory}
