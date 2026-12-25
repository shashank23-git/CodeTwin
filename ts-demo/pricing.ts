export function coupon(enabled: boolean): number {
  return 0;
}

export function delivery(total: number, member: boolean): number {
  return total >= 500 ? 0 : 40;
}
