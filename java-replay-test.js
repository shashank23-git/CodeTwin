'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {planJava} = require('./java-replay')
const {validateJavaHistory} = require('./java-files')

const base = [
  'public class Pricing {',
  '    static int coupon(boolean enabled) { return 0; }',
  '    static int delivery(int total, boolean member) {',
  '        return total >= 500 ? 0 : 40;',
  '    }',
  '}',
  ''
].join('\r\n')
const faulty = base.replace('return 0;', 'return enabled ? 50 : 0;').replace('>=', '>')
const member = faulty.replace('return total', 'return member || total')
const history = (...versions) => versions.map((text,i) => ({
  id:i+11, files:{'Pricing.java':text,'PricingTest.java':'class PricingTest {}'}
}))
const delivery = (...versions) => planJava(history(...versions),1).find(c=>c.skip.function==='delivery')

test('Java search refuses recording gaps, file mismatches and changed tests', () => {
  const points = history(base, faulty, member)
  validateJavaHistory(points)
  assert.throws(()=>validateJavaHistory([points[0], points[2]]), /gap/)
  assert.throws(()=>validateJavaHistory([points[0], {...points[1], segment:2}]), /gap/)
  points[1].files['Other.java'] = 'class Other {}'
  assert.throws(()=>validateJavaHistory(points), /files changed/)
  delete points[1].files['Other.java']
  points[1].files['PricingTest.java'] += '// changed'
  assert.throws(()=>validateJavaHistory(points), /Tests changed/)
})

test('Java transactions reject test edits and roll back a failed post-apply check', async t => {
  const fs = require('node:fs'), path = require('node:path')
  const {prepare} = require('./apply')
  const tmp = fs.mkdtempSync(path.join(require('node:os').tmpdir(),'ct-java-apply-'))
  t.after(()=>fs.rmSync(tmp,{recursive:true,force:true,maxRetries:3}))
  const root = path.join(tmp,'project'), storage = path.join(tmp,'history')
  fs.mkdirSync(root)
  const original = history(member)[0].files
  for (const [name,text] of Object.entries(original)) fs.writeFileSync(path.join(root,name),text)
  const fixed = {...original,'Pricing.java':member.replace('> 500','>= 500')}
  assert.throws(()=>prepare(root,original,fixed,storage))
  assert.throws(()=>prepare(root,original,{...original,'PricingTest.java':'changed'},storage,true))
  const tx = prepare(root,original,fixed,storage,true)
  await assert.rejects(tx.apply(async()=>false),/Original restored/)
  assert.equal(fs.readFileSync(path.join(root,'Pricing.java'),'utf8'), member)
  assert.equal(fs.readFileSync(tx.restorePoint,'utf8'),member)
})

test('omit one boundary change, retaining a coupon and later member guard with CRLF', () => {
  const live = '// Other changes shift the line\r\n'+member
  const points = history(base, faulty, live)
  const untouched = JSON.stringify(points)
  const options = planJava(points,1)
  assert.deepEqual(options.map(c=>c.skip.function),['coupon','delivery'])
  assert.equal(options[0].text,live.replace('return enabled ? 50 : 0;', 'return 0;'))
  assert.equal(options[1].text,live.replace('> 500','>= 500'))
  assert.equal(options[1].skip.line,3)
  assert.equal(options[1].skip.id,12)
  assert.equal(JSON.stringify(points), untouched)
})

test('target only the observed regression checkpoint and leave tests unchanged', () => {
  const points = history(base,base.replace('return 0;','return enabled ? 50 : 0;'),faulty)
  points[2].files['PricingTest.java'] = faulty
  const options = planJava(points,2)
  assert.equal(options.length,1)
  assert.equal(options[0].skip.name,'Pricing.java')
  assert.equal(options[0].text,points[1].files['Pricing.java'])
})

test('later replacement or loss of the tracked comparison cannot be ignored', () => {
  for (const changed of [
    faulty.replace('500','700'),
    faulty.replace('delivery','fee'),
    member.replace('||','&&'),
    member.replace('40;', '20;'),
    member.replace('return member', 'int saved = 1; return member')
  ]) {
    const option = delivery(base,faulty,changed,member)
    assert.equal(option.text,undefined)
    assert.match(option.conflict,/#13/)
  }
  assert.ok(delivery(base,faulty,member,faulty).conflict)
})

test('assignment replay respects statement boundaries and ignores comments and literals', () => {
  const old = 'class P { int fee(int n) { String s = "}"; /* ; { */ boolean free = n >= 5; return free ? 0 : 1; } }'
  const bad = old.replace('>=','>')
  const now = bad.replace('= n >','= vip || n >')
  const options = planJava(history(old,bad,now),1)
  assert.equal(options.length,1)
  assert.equal(options[0].text,now.replace('n >','n >='))
})

test('ambiguous methods, nested blocks and unparsed input produce no recovery', () => {
  for (const text of [
    'class P { int f(){return 1;} int f(int n){return 2;} }',
    'class P { int f(int x){ x = 1; x = 1; return x; } }',
    'class P { int f(){ if (ok) {return 1;} return 2; } }',
    'class P { int f(){ return 1; }',
    'class P { int f(){ return 1; } } /* incomplete',
    'class P { int f(){ return 1; } } // \\u007d'
  ]) assert.deepEqual(planJava(history(text,text.replace('1','3')),1),[])
})

test('bound the number of candidate compilations', () => {
  const many = 'class P {'+Array.from({length:9},(_,i)=>'int m'+i+'(){return 0;}').join('')+'}'
  assert.throws(()=>planJava(history(many,many.replaceAll('return 0','return 1')),1), /eight/)
})
