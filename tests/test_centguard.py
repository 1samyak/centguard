import json
import random
import subprocess
import sys
import unittest
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_DOWN, ROUND_UP, ROUND_FLOOR, ROUND_CEILING, localcontext

from centguard import Money, MoneyError, allocate, reconcile, round_minor


class RoundingTests(unittest.TestCase):
    def test_known_ties(self):
        for amount, mode, expected in [
            ("1.005", "half_even", 100), ("1.015", "half_even", 102),
            ("-1.005", "half_even", -100), ("-1.015", "half_even", -102),
            ("1.005", "half_up", 101), ("-1.005", "half_up", -101),
            ("-1.001", "floor", -101), ("-1.009", "ceiling", -100),
            ("1.001", "away_zero", 101), ("-1.009", "toward_zero", -100),
            ("-0.000", "half_up", 0),
        ]:
            with self.subTest(amount=amount, mode=mode):
                self.assertEqual(round_minor(amount, 2, mode), expected)

    def test_increment_and_no_double_rounding(self):
        self.assertEqual(round_minor("1.0249", 2, "half_up", 5), 100)
        self.assertEqual(round_minor("1.025", 2, "half_up", 5), 105)
        self.assertEqual(round_minor("-1.025", 2, "half_even", 5), -100)
        self.assertEqual(round_minor("1.075", 2, "half_even", 5), 110)
        self.assertEqual(round_minor("1.49", 0, "half_up", 1), 1)

    def test_decimal_oracle(self):
        # 10,000 independent Decimal scale-only vectors, seeded and reproducible.
        modes = {"half_even": ROUND_HALF_EVEN, "half_up": ROUND_HALF_UP,
                 "toward_zero": ROUND_DOWN, "away_zero": ROUND_UP,
                 "floor": ROUND_FLOOR, "ceiling": ROUND_CEILING}
        rng = random.Random(812)
        with localcontext() as ctx:
            ctx.prec = 100
            for _ in range(10_000):
                value = f"{rng.choice(['-', ''])}{rng.randrange(10**30)}.{rng.randrange(10**10):010d}"
                scale = rng.randrange(13)
                mode = rng.choice(list(modes))
                oracle = int((Decimal(value) * Decimal(10**scale)).to_integral_value(rounding=modes[mode]))
                self.assertEqual(round_minor(value, scale, mode), oracle)

    def test_invalid_inputs(self):
        for amount in [1.23, "1e3", ".3", "1.", " 2", "NaN", "1,000", "１２", "9"*65]:
            with self.subTest(amount=amount), self.assertRaises(MoneyError):
                round_minor(amount, 2, "half_even")
        for scale, mode, increment in [(True, "half_up", 1), (-1, "floor", 1),
                                       (13, "floor", 1), (2, "bogus", 1),
                                       (2, "half_up", 0), (2, "half_up", True)]:
            with self.assertRaises(MoneyError):
                round_minor("2", scale, mode, increment)
        with self.assertRaises(MoneyError):
            round_minor("9"*64, 12, "half_up")


class MoneyTests(unittest.TestCase):
    def test_format_and_arithmetic(self):
        self.assertEqual((Money("INR", 2, 123) + Money("INR", 2, -3)).decimal(), "1.20")
        self.assertEqual((Money("EUR", 3, 0) - Money("EUR", 3, 10)).decimal(), "-0.010")
        self.assertEqual(Money("JPY", 0, 9).decimal(), "9")
        self.assertEqual(Money("INR", 2, 0).decimal(), "0.00")

    def test_fail_closed(self):
        for value in [Money("USD", 2, 10), Money("INR", 3, 10), 1]:
            for op in [lambda x: Money("INR", 2, 1) + x, lambda x: Money("INR", 2, 1) - x]:
                with self.assertRaises(MoneyError):
                    op(value)
        for policy in [("inr", 2, 0), ("INR", 2, True), ("INR", 2, 10**64)]:
            with self.assertRaises(MoneyError):
                Money(*policy)


class AllocationTests(unittest.TestCase):
    def test_signed_ties_and_zero(self):
        weights = {"c": 1, "a": 1, "b": 1, "d": 0}
        for sign in [-1, 1]:
            result = allocate(Money("INR", 2, sign*1000), weights)
            self.assertEqual({k: v.minor for k,v in result.items()},
                             {"a": sign*334, "b": sign*333, "c": sign*333, "d": 0})
        self.assertTrue(all(m.minor == 0 for m in allocate(Money("INR", 2, 0), weights).values()))

    def test_conservation_and_permutation(self):
        rng = random.Random(59)
        for _ in range(3000):
            inc = rng.choice([1, 5, 10])
            minor = rng.randrange(-100000, 100000) * inc
            total = Money("INR", 2, minor)
            weights = {f"r{x}": rng.randrange(1000) for x in range(rng.randrange(1,20))}
            weights["must"] = 1
            result = allocate(total, weights, increment=inc)
            self.assertEqual(result, allocate(total, dict(reversed(list(weights.items()))), increment=inc))
            self.assertEqual(sum(m.minor for m in result.values()), minor)
            for key, share in result.items():
                self.assertEqual(share.minor % inc, 0)
                self.assertGreaterEqual(share.minor * minor, 0)
                self.assertLess(abs(abs(share.minor)*sum(weights.values()) - abs(minor)*weights[key]), inc*sum(weights.values()))
                if not weights[key]:
                    self.assertEqual(share.minor, 0)

    def test_invalid_weights(self):
        total = Money("INR", 2, 1001)
        for weights in [{}, {"a":0}, {"a":-1}, {"a":True}, {" ":1}, {"b":1.0}]:
            with self.assertRaises(MoneyError):
                allocate(total, weights)
        with self.assertRaises(MoneyError):
            allocate(total, {"a":1}, increment=5)


class ReconcileTests(unittest.TestCase):
    def test_signed_delta_and_tolerance(self):
        e = Money("INR", 2, 100)
        items = [Money("INR", 2, 80), Money("INR", 2, 18)]
        self.assertEqual(reconcile(e, items)["delta"].minor, -2)
        self.assertFalse(reconcile(e, items)["matches"])
        self.assertTrue(reconcile(e, items, 2)["matches"])

    def test_invalid(self):
        e = Money("INR", 2, 100)
        for entries, tolerance in [([],0), ([Money("USD",2,100)],0),([e],-1)]:
            with self.assertRaises(MoneyError):
                reconcile(e,entries,tolerance)


class CLITests(unittest.TestCase):
    def invoke(self, *args, payload=None):
        return subprocess.run([sys.executable,"-m","centguard",*args], input=payload,
                              text=True,capture_output=True)

    def test_round_and_allocate(self):
        res = self.invoke("round","1.005","--currency","INR","--scale","2","--mode","half_even")
        self.assertEqual(res.returncode,0,res.stderr)
        self.assertEqual(json.loads(res.stdout)["minor"],100)
        res = self.invoke("allocate","examples/allocate.json")
        self.assertEqual(res.returncode,0,res.stderr)
        self.assertEqual(json.loads(res.stdout)["north"]["minor"],334)

    def test_check_and_errors(self):
        res = self.invoke("check","examples/check.json")
        self.assertEqual(res.returncode,0,res.stderr)
        obj = {"expected":{"currency":"INR","scale":2,"minor":100},
               "entries":[{"currency":"INR","scale":2,"minor":99}],"tolerance_minor":0}
        res = self.invoke("check","-",payload=json.dumps(obj))
        self.assertEqual(res.returncode,1)
        self.assertFalse(json.loads(res.stdout)["matches"])
        for invalid in ['{"total":1,"total":2}', '{"total":NaN}', 'null']:
            res = self.invoke("allocate","-",payload=invalid)
            self.assertEqual(res.returncode,2)
            self.assertIn("centguard:",res.stderr)


if __name__ == "__main__":
    unittest.main()
