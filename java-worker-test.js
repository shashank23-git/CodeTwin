'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {runJava} = require('./java-worker')

const pricing = 'class Pricing { static int fee(int n) { return n >= 500 ? 0 : 40; } }'
function suite(body) {
  return {
    'Pricing.java': pricing,
    'PricingTest.java': 'class PricingTest { public static void main(String[] args) { ' + body + ' } }'
  }
}

test('real assertions, sorted test IDs and clean copies between runs', async () => {
  const files = suite('System.out.println("pass"); assert Pricing.fee(500) == 0;')
  files['CartTest.java'] = `class CartTest {
    public static void main(String[] args) throws Exception {
      java.nio.file.Files.createFile(java.nio.file.Path.of("marker.tmp"));
      assert Pricing.fee(499) == 40;
    }
  }`
  const tests = ['CartTest', 'PricingTest']
  const broken = {...files, 'Pricing.java':pricing.replace('>=', '>')}
  assert.deepEqual(await runJava(broken), {status:'fail', tests, failed:['PricingTest']})
  assert.deepEqual(await runJava(files), {status:'pass', tests, failed:[]})
})

test('invalid inputs and pre-cancelled runs never reach the compiler', async () => {
  await assert.rejects(runJava({'Pricing.java':pricing}), /Test/)
  await assert.rejects(runJava({...suite(''), '../Escape.java':''}), /Java/)
  await assert.rejects(runJava({...suite(''), 'extra.js':''}), /Java/)
  await assert.rejects(runJava(suite(''), {isCancellationRequested:true}), /Cancelled/)
})

test('broken setup, abnormal exit and non-assertion exceptions are incomplete', async () => {
  await assert.rejects(runJava(suite('broken syntax')), /compilation failed/)
  await assert.rejects(runJava({...suite(''), 'PricingTest.java':'class PricingTest {}'}), /main/)
  await assert.rejects(runJava(suite('throw new IllegalStateException("AssertionError");')), /runtime/)
  await assert.rejects(runJava(suite('System.exit(0);')), /early exit/)
})

test('cancelling during execution kills the active child and disposes the listener', async () => {
  let active = null
  const token = {
    isCancellationRequested:false,
    onCancellationRequested(fn) {
      active = fn
      const timer = setTimeout(() => { this.isCancellationRequested = true; fn() }, 75)
      return {dispose() { clearTimeout(timer); active = null }}
    }
  }
  await assert.rejects(runJava(suite('while (true) {}'), token), /Cancelled/)
  assert.equal(active, null)
})
