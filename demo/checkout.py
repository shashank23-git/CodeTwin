from pricing import coupon_discount, delivery_fee


def total(subtotal, coupon=False, member=False):
    return subtotal + delivery_fee(subtotal, member) - coupon_discount(coupon)
