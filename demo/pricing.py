def coupon_discount(coupon):
    return 0


def delivery_fee(subtotal, member):
    free = subtotal >= 500
    return 0 if free else 40
