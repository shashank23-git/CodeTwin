import unittest
from checkout import total


class CheckoutTests(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(total(500), 500)

    def test_coupon(self):
        self.assertEqual(total(300, coupon=True), 290)

    def test_member(self):
        self.assertEqual(total(300, member=True), 300)
