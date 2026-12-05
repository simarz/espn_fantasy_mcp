import unittest

from league import cached


class TestCache(unittest.TestCase):
    def test_reuses_within_ttl_per_args(self):
        calls = []

        @cached(60)
        def f(x, y=0):
            calls.append((x, y))
            return x + y

        self.assertEqual([f(1), f(1), f(2), f(1, y=3), f(1, y=3)], [1, 1, 2, 4, 4])
        self.assertEqual(calls, [(1, 0), (2, 0), (1, 3)])

    def test_expires(self):
        calls = []

        @cached(0)
        def f():
            calls.append(1)

        f(), f()
        self.assertEqual(len(calls), 2)

    def test_errors_not_cached(self):
        calls = []

        @cached(60)
        def f():
            calls.append(1)
            raise RuntimeError("ESPN down")

        for _ in range(2):
            with self.assertRaises(RuntimeError):
                f()
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
