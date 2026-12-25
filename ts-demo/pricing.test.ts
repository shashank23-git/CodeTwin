import test from 'node:test';
import assert from 'node:assert/strict';
import {coupon, delivery} from './pricing.ts';

test('delivery below 500 costs 40', () => {
  assert.equal(delivery(499, false), 40);
});

test('free delivery starts at 500', () => {
  assert.equal(delivery(500, false), 0);
});

test('delivery above 500 is free', () => {
  assert.equal(delivery(501, false), 0);
});

test('no discount without a coupon', () => {
  assert.equal(coupon(false), 0);
});
