'use strict'
// A clue for simple numeric boundary edits, not a claim about causation.
function comparisonChange(before,after,names) {
  for (const name of names) {
    const left=before[name].split('\n'), right=after[name].split('\n')
    if (left.length!==right.length) continue
    for (let i=0;i<left.length;i++) {
      if (left[i]===right[i] || left[i].length>1024 || right[i].length>1024) continue
      const token=/([<>]=?)\s*(-?\d+(?:\.\d+)?)\b/
      const a=left[i].match(token), b=right[i].match(token)
      if (!a||!b||a[1]===b[1]||a[1][0]!==b[1][0]||a[2]!==b[2]) continue
      if (left[i].replace(token,'')!==right[i].replace(token,'')) continue
      if (/['"`#]|\/\/|\/\*/.test(left[i].slice(0,a.index))) continue
      return {name,line:i+1,from:a[1],to:b[1],value:b[2]}
    }
  }
}

module.exports={comparisonChange}
