export function coupon(enabled) {
  return 0;
}

export function delivery(total, member) {
  return total >= 500 ? 0 : 40;
}
