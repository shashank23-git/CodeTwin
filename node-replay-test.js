'use strict'
const assert = require('node:assert/strict')
const test = require('node:test')
const {planNode} = require('./node-replay')

function history(ext,...versions) {
  return versions.map((text,i)=>({
    id:11+i, segment:0, files:{['pricing.'+ext]:text,['pricing.test.'+ext]:'function example() { return 1; }'}
  }))
}

for (const ext of ['js','ts']) {
  test(ext+' replay restores one boundary, preserving coupon, later guard and shifted CRLF lines',()=>{
    const params = ext === 'ts' ? '(total: number, member: boolean): number' : '(total, member)'
    const before = 'export function coupon() { return 0; }\r\nexport function delivery'+params+
      ' {\r\n  return total >= 500 ? 0 : 40;\r\n}\r\n'
    const faulty = before.replace('return 0','return 50').replace('>=','>')
    const latest = '// unrelated\r\n'+faulty.replace('return total','return member || total')
    const points = history(ext,before,faulty,latest)
    const snapshot = JSON.stringify(points)
    const options = planNode(points,1)
    assert.deepEqual(options.map(c=>c.skip.function),['coupon','delivery'])
    assert.equal(options[1].skip.id,12)
    assert.equal(options[1].skip.line,2)
    assert.equal(options[1].text,latest.replace('> 500','>= 500'))
    assert.equal(options[0].text,latest.replace('return 50','return 0'))
    assert.equal(JSON.stringify(points),snapshot)
  })
}

test('CommonJS, typed declarations, arrows and optional trailing semicolons',()=>{
  for (const text of [
    'exports.fee = function(total) { return total >= 500 ? 0 : 40; }',
    'function fee(total) { return total >= 500 ? 0 : 40 }\nmodule.exports = { fee }',
    'export const fee = (total: number): number => total >= 500 ? 0 : 40;\n',
    'const fee = total => total >= 500 ? 0 : 40\nmodule.exports = { fee }',
    'module.exports.fee = (total) => { return total >= 500 ? 0 : 40; }',
    'function fee(total: number) { const free: boolean = total >= 500; return free ? 0 : 40; }'
  ]) {
    const [candidate] = planNode(history(text.includes(': number')?'ts':'js',text,text.replace('>=','>')),1)
    assert.equal(candidate?.skip.function,'fee',text)
    assert.equal(candidate?.text,text)
  }
})

test('finds only the first regressing transition and ignores test edits',()=>{
  const base = 'function fee() { return 1; }'
  const points = history('js',base,base.replace('1','2'),base.replace('1','3'))
  points[2].files['pricing.test.js'] = base.replace('1','4')
  const options = planNode(points,2)
  assert.equal(options.length,1)
  assert.equal(options[0].text,points[1].files['pricing.js'])
  assert.equal(options[0].skip.id,13)
})

test('loss, overwrite or ambiguous movement of a statement cannot be replayed',()=>{
  const base = 'function fee(n) { return n >= 500 ? 0 : 40; }'
  const bad = base.replace('>=','>')
  for (const text of [bad.replace('500','550'), bad.replace('fee','total'), '',
    bad.replace('n >','member && n >'),bad+'\n'+bad, bad.replace('n >','member || n >').replace('40','50')]) {
    const [option] = planNode(history('js',base,bad,text,bad),1)
    assert.equal(option.text,undefined)
    assert.match(option.conflict,/#13/)
  }
})

test('ignore duplicate names, nested blocks, quoted text and malformed sources',()=>{
  for (const source of [
    'function f(){return 1;} function f(){return 2;}',
    'function f(){ if(ok) { return 1; } return 2; }',
    'function f(){ x = 1; x = 2; return x; }',
    'const f = n => n + 1, unrelated = 2;',
    'function f(){ const x = 1, y = 2; return x + y; }',
    'const fake = "function f() { return 1; }";',
    '// function f() { return 1; }\n',
    'function f(){ return 1;',
    'function f(){ return 1; } /* unfinished',
    'function f(){ return 1; } x /* unfinished',
    'function f(){ return /1/.test("x"); }'
  ]) assert.deepEqual(planNode(history('js',source,source.replace('1','3')),1),[],source)
})

test('limit replay work for large transitions',()=>{
  const source = Array.from({length:9},(_,i)=>'function f'+i+'(){return 1;}').join('\n')
  assert.throws(()=>planNode(history('js',source,source.replaceAll('return 1','return 2')),1),/eight/)
})
