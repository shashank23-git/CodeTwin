import React from 'react'

type Order = { total: number, member: boolean }

export function coupon(enabled: boolean) {
  return 0;
}

export function Delivery({ total, member }: Order) {
  const fee = total >= 500 ? 0 : 40;
  return <span>Delivery: ₹{fee}</span>;
}
