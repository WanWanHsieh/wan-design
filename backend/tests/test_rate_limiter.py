import unittest

from app.core import rate_limiter
from app.core.rate_limiter import RateLimiter, pick_client_ip


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class RateLimiterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.limiter = RateLimiter(clock=self.clock)

    def test_allows_up_to_limit_then_blocks(self) -> None:
        for _ in range(3):
            self.assertEqual(self.limiter.check("k", 3, 60), 0)
        self.assertGreater(self.limiter.check("k", 3, 60), 0)

    def test_retry_after_counts_down_to_oldest_hit_expiry(self) -> None:
        self.limiter.check("k", 2, 60)  # t=1000
        self.clock.now += 10
        self.limiter.check("k", 2, 60)  # t=1010
        self.clock.now += 5  # t=1015; oldest hit leaves the window at t=1060
        self.assertEqual(self.limiter.check("k", 2, 60), 45)

    def test_allowed_again_after_window(self) -> None:
        self.limiter.check("k", 1, 60)
        self.assertGreater(self.limiter.check("k", 1, 60), 0)
        self.clock.now += 60
        self.assertEqual(self.limiter.check("k", 1, 60), 0)

    def test_blocked_attempts_are_not_recorded(self) -> None:
        self.limiter.check("k", 1, 60)  # t=1000
        for _ in range(20):  # hammering while blocked must not extend the block
            self.clock.now += 1
            self.assertGreater(self.limiter.check("k", 1, 60), 0)
        self.clock.now = 1060
        self.assertEqual(self.limiter.check("k", 1, 60), 0)

    def test_keys_are_independent(self) -> None:
        self.limiter.check("a", 1, 60)
        self.assertGreater(self.limiter.check("a", 1, 60), 0)
        self.assertEqual(self.limiter.check("b", 1, 60), 0)

    def test_prune_respects_each_keys_own_window(self) -> None:
        # Regression: a short-window caller used to prune long-window keys that were still blocking.
        self.limiter.check("long", 1, 3600)  # t=1000
        self.clock.now += 700  # past a 600s window, well inside the 3600s window
        self.limiter._prune(self.clock.now)
        self.assertGreater(self.limiter.check("long", 1, 3600), 0)

    def test_frequent_short_window_calls_do_not_reset_long_window(self) -> None:
        self.limiter.check("order:ip", 1, 3600)
        self.clock.now += 700
        for _ in range(1500):  # crosses several automatic prune cycles
            self.limiter.check("lookup:ip", 1000000, 600)
        self.assertGreater(self.limiter.check("order:ip", 1, 3600), 0)

    def test_reset_clears_state(self) -> None:
        self.limiter.check("k", 1, 60)
        self.limiter.reset()
        self.assertEqual(self.limiter.check("k", 1, 60), 0)

    def test_prune_drops_stale_keys(self) -> None:
        for i in range(10):
            self.limiter.check(f"k{i}", 5, 60)
        self.clock.now += 120
        self.limiter._prune(self.clock.now)
        self.assertEqual(len(self.limiter._hits), 0)

    def test_key_cap_bounds_memory(self) -> None:
        original = rate_limiter.MAX_KEYS
        rate_limiter.MAX_KEYS = 100
        try:
            for i in range(300):
                self.limiter.check(f"k{i}", 5, 3600)
            self.assertLessEqual(len(self.limiter._hits), 100)
        finally:
            rate_limiter.MAX_KEYS = original


class PickClientIpTest(unittest.TestCase):
    def test_uses_rightmost_forwarded_entry(self) -> None:
        # A client-supplied left entry must not be trusted; the proxy appends the real one.
        self.assertEqual(pick_client_ip("6.6.6.6, 203.0.113.7", "10.0.0.1"), "203.0.113.7")

    def test_single_forwarded_entry(self) -> None:
        self.assertEqual(pick_client_ip("203.0.113.7", "10.0.0.1"), "203.0.113.7")

    def test_from_right_skips_shared_proxy_entry(self) -> None:
        self.assertEqual(pick_client_ip("203.0.113.7, 172.70.1.1", "10.0.0.1", from_right=2), "203.0.113.7")

    def test_from_right_is_clamped_to_available_entries(self) -> None:
        self.assertEqual(pick_client_ip("203.0.113.7", "10.0.0.1", from_right=5), "203.0.113.7")
        self.assertEqual(pick_client_ip("203.0.113.7, 1.1.1.1", "10.0.0.1", from_right=0), "1.1.1.1")

    def test_falls_back_to_peer_host(self) -> None:
        self.assertEqual(pick_client_ip(None, "10.0.0.1"), "10.0.0.1")
        self.assertEqual(pick_client_ip("", "10.0.0.1"), "10.0.0.1")
        self.assertEqual(pick_client_ip(" , ", "10.0.0.1"), "10.0.0.1")

    def test_unknown_when_nothing_available(self) -> None:
        self.assertEqual(pick_client_ip(None, None), "unknown")


if __name__ == "__main__":
    unittest.main()
