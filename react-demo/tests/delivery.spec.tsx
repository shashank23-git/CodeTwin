import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Delivery, coupon } from '../src/checkout/Delivery'

test('below the threshold', () => {
  expect(renderToStaticMarkup(<Delivery total={499} member={false} />))
    .toBe('<span>Delivery: ₹40</span>')
})

test('free delivery starts at 500', () => {
  expect(renderToStaticMarkup(<Delivery total={500} member={false} />))
    .toBe('<span>Delivery: ₹0</span>')
})

test('coupon disabled', () => {
  expect(coupon(false)).toBe(0)
})
