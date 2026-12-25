'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {reviewSource} = require('./source-scope')
const {safeName,checkedScope} = require('./source-files')
const {scopeReport} = require('./scope-report')

test('only supported, unambiguous root files and tracked scopes are accepted', () => {
  const valid = ['Pricing.java','coupon.ts','price-helper.js','foo.test.ts','test_price.py']
  for (const name of valid) assert.equal(safeName(name),true,name)
  for (const name of ['../a.ts','a\\b.java','/foo.js','.env.ts','notes.txt','a..ts','CON.js',
                       'file.ts:stream','__init__.py','a.js\n',null]) assert.equal(safeName(name),false)
  assert.equal(checkedScope(' Pricing.java:fee ',valid),'Pricing.java:fee')
  for (const value of ['unknown.js','coupon.ts:','coupon.ts:foo:bar','test_price.py:bad-name'])
    assert.throws(()=>checkedScope(value,valid),/tracked file/)
})

test('a single checkpoint can include Python and TypeScript without executing either project file', () => {
  const before = {'coupon.ts':'export function fee() { return 40 }',
    'cart.py':'raise Exception("do not run")\ndef total():\n    return 500\n'}
  const after = {'coupon.ts':before['coupon.ts'].replace('40','20'),
    'cart.py':before['cart.py'].replace('500','540')}
  const python = process.env.CODETWIN_PYTHON || (process.platform==='win32'?'python':'python3')
  const {lines} = scopeReport(before,after,'cart.py:total',python)
  assert.ok(lines.some(line=>line.includes('cart.py:total') && line.startsWith('Changed')))
  assert.ok(lines.some(line=>line.includes('coupon.ts:fee') && line.includes('Outside scope')))
  assert.ok(!lines.some(line=>line.includes('Review incomplete')))
})

test('Java method review flags an unrelated delivery edit and finds a likely caller', () => {
  const pricing = `public class Pricing {
    public static int coupon(int x) { return 0; }
    int delivery(int subtotal) { return subtotal >= 500 ? 0 : 40; }
  }`
  const before = {'Pricing.java':pricing, 'Cart.java':
    'class Cart {\n int total() { return Pricing.delivery(500); }\n}'}
  const after = {...before, 'Pricing.java':pricing.replace('return 0','return 50').replace('>=','>')}
  const {lines} = reviewSource(before,after,'Pricing.java:coupon')
  assert.ok(lines.includes('Changed · Pricing.java:coupon'))
  assert.ok(lines.includes('Changed · Pricing.java:delivery · Outside scope'))
  assert.ok(lines.includes('Possible caller · Cart.java:2 → Pricing.java:delivery'))
})

test('JS function and lexical call sites ignore comments and quoted braces', () => {
  const before = {'price-helper.js':'export function fee(x) { /* } */ return x + "}"; }',
    'app.test.ts':'// fee(1)\n"fee(0)"\nfee(2)'}
  const after = {...before, 'price-helper.js':before['price-helper.js'].replace('x +','2 +')}
  const {lines} = reviewSource(before,after,'price-helper.js:fee')
  assert.equal(lines[0],'Changed · price-helper.js:fee')
  assert.deepEqual(lines.filter(x=>x.includes('Possible caller')),['Possible caller · app.test.ts:3 → price-helper.js:fee'])
  assert.doesNotMatch(lines.join(' '),/Outside scope/)
})

test('TS typed arrows and class methods are reviewed separately', () => {
  const code = `export const discount = (n: number): number => n * 0.1
const fee = n => { return 40 }
class Cart { public total(n: number): number { return n; } }`
  const after = code.replace('0.1','0.2').replace('40','30').replace('return n','return n+1')
  const {lines} = reviewSource({'p.ts':code},{'p.ts':after},'p.ts:discount')
  assert.equal(lines[0],'Changed · p.ts:discount')
  assert.ok(lines.includes('Changed · p.ts:fee · Outside scope'))
  assert.ok(lines.includes('Changed · p.ts:total · Outside scope'))
})

test('files and methods can be added and removed, including alongside module edits', () => {
  const code = 'const LIMIT = 20; function a() { return LIMIT }'
  const next = 'const LIMIT = 30; function b() { return LIMIT }'
  const {lines} = reviewSource({'x.js':code},{'x.js':next},'x.js:b')
  assert.ok(lines.includes('Added · x.js:b'))
  assert.ok(lines.includes('Removed · x.js:a · Outside scope'))
  assert.ok(lines.includes('Module or text changed · x.js · Outside scope'))
  assert.match(reviewSource({}, {'x.js':code}, 'a.py:f').lines.join(' '), /Outside scope/)
  assert.doesNotMatch(reviewSource({'x.js':code}, {}, 'x.js').lines.join(' '), /Outside scope/)
})

test('malformed code and overloaded methods get a file-level warning', () => {
  for (const code of ['class X { void x() {', 'class X { void x(){} void x(int y){} }', '/*']) {
    const {lines} = reviewSource({}, {'X.java':code}, 'Other.java')
    assert.match(lines[0],/Review incomplete.*X.java.*Outside scope/)
    const same = reviewSource({}, {'X.java':code}, 'X.java:x')
    assert.match(same.lines[0],/Cannot verify function scope/)
    assert.doesNotMatch(same.lines[0],/Outside scope/)
  }
})

test('unchanged files, unspecified scope and inert source', () => {
  const data = {'cart.js':'throw Error("never run!"); function x() { return 0 }'}
  assert.deepEqual(reviewSource(data,data).lines,['No edits between these checkpoints.'])
  assert.doesNotMatch(reviewSource({},data).lines.join(' '), /Outside scope/)
})
