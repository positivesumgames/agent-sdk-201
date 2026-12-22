import unittest

from pricing import order_total_cents


class TestOrderTotal(unittest.TestCase):
    def test_below_threshold_has_no_discount(self):
        self.assertEqual(order_total_cents(1000, 9), 9000)

    def test_threshold_quantity_gets_discount(self):
        self.assertEqual(order_total_cents(1000, 10), 9000)

    def test_discount_rounds_to_nearest_cent(self):
        # subtotal 10989, discount 1098.9 -> 1099
        self.assertEqual(order_total_cents(999, 11), 9890)

    def test_discount_tie_rounds_half_up(self):
        # subtotal 25, discount 2.5 -> 3 (Python's round() gives 2)
        self.assertEqual(order_total_cents(1, 25), 22)

    def test_small_amounts(self):
        self.assertEqual(order_total_cents(5, 10), 45)


if __name__ == "__main__":
    unittest.main()
