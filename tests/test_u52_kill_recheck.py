"""v0.2.9 (U52): STOP wins the race.

Two gaps the sweep-11 rival watch found, both verified in code:
(a) broker.open_position never re-checked the kill latch, so a KILL
    landing between the policy approval and the fill still opened
    the order (flattened next tick, but opened after STOP);
(b) the run loop slept one blocking time.sleep(pace) between ticks,
    so a manual STOP in live mode (pace 30) waited up to 30 s.

These tests lock both fixes: the executor refuses after STOP, and
the inter-tick sleep wakes within ~1 s of a trip.
"""

import tempfile
import threading
import time
import unittest
from pathlib import Path

from agent.broker import KillRefusedError, PaperBroker
from agent.config import load_config
from agent.run import _interruptible_sleep, run_agent


class _FakeKill:
    """Kill switch stand-in whose trip is flipped by a timer."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def trip(self) -> None:
        self._event.set()

    def is_tripped(self) -> bool:
        return self._event.is_set()


class TestExecutorKillRecheck(unittest.TestCase):
    def test_open_refused_when_kill_tripped(self):
        """A KILL between approval and fill must open nothing: no
        position, no fee, no fill, and positions.json byte-identical."""
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "positions.json"
            broker = PaperBroker(
                starting_equity=10_000.0, state_path=state_path,
                kill_check=lambda: False,
            )
            broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                                 49000.0, 52000.0, tick=1, atr=100.0)
            before = state_path.read_bytes()
            cash_before = broker.cash
            broker.kill_check = lambda: True
            with self.assertRaises(KillRefusedError):
                broker.open_position("ETH/USD", "long", 0.1, 3000.0,
                                     2900.0, 3200.0, tick=2, atr=50.0)
            self.assertEqual(len(broker.positions), 1)
            self.assertEqual(broker.cash, cash_before)
            self.assertEqual(len(broker.fills), 1)
            self.assertEqual(state_path.read_bytes(), before)

    def test_replay_still_returns_original_when_kill_tripped(self):
        """An already-executed decision returns its original fill
        (replay=True) even after STOP — returning it changes no
        state, so the re-check must not block the replay path."""
        broker = PaperBroker(starting_equity=10_000.0,
                             kill_check=lambda: False)
        first = broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                                     49000.0, 52000.0, tick=1, atr=100.0)
        broker.kill_check = lambda: True
        replay = broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                                      49000.0, 52000.0, tick=1, atr=100.0)
        self.assertTrue(replay.replay)
        self.assertEqual(replay.price, first.price)
        self.assertEqual(len(broker.positions), 1)

    def test_close_still_allowed_when_kill_tripped(self):
        """Closing is never blocked (U29): a kill must always be
        able to flatten, even with the executor re-check live."""
        broker = PaperBroker(starting_equity=10_000.0,
                             kill_check=lambda: False)
        broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                             49000.0, 52000.0, tick=1, atr=100.0)
        broker.kill_check = lambda: True
        trade = broker.close_position(broker.positions[0], price=51000.0,
                                      tick=3, reason="test-close")
        self.assertEqual(len(broker.positions), 0)
        # entry 50010 (50000 + 0.1 ATR slip of 10), exit 51000:
        # 0.01 * 990 - fee 0.51 = 9.39
        self.assertAlmostEqual(trade.pnl, 9.39, places=2)

    def test_open_allowed_when_kill_clear(self):
        """Sanity: with the switch clear the re-check changes
        nothing — a normal open still fills."""
        broker = PaperBroker(starting_equity=10_000.0,
                             kill_check=lambda: False)
        fill = broker.open_position("ETH/USD", "short", 0.1, 3000.0,
                                    3100.0, 2800.0, tick=1, atr=50.0)
        self.assertFalse(fill.replay)
        self.assertEqual(len(broker.positions), 1)


class TestInterruptibleSleep(unittest.TestCase):
    def test_sleep_returns_early_on_trip(self):
        """A 5 s sleep with STOP at 0.5 s must return True in ~1 s
        (first 1 s chunk boundary), not after the full 5 s."""
        kill = _FakeKill()
        threading.Timer(0.5, kill.trip).start()
        start = time.monotonic()
        tripped = _interruptible_sleep(5.0, kill)
        elapsed = time.monotonic() - start
        self.assertTrue(tripped)
        self.assertGreaterEqual(elapsed, 0.4)
        self.assertLess(elapsed, 2.5)

    def test_sleep_full_when_clear(self):
        """With the switch clear the sleep still lasts the whole
        pace — chunking must not shorten a healthy run's timing."""
        kill = _FakeKill()
        start = time.monotonic()
        tripped = _interruptible_sleep(0.3, kill)
        elapsed = time.monotonic() - start
        self.assertFalse(tripped)
        self.assertGreaterEqual(elapsed, 0.25)


class TestKillMidSleepRun(unittest.TestCase):
    def test_kill_mid_sleep_ends_run_fast(self):
        """End to end: a run with pace 3 s and STOP written 0.3 s
        into the first sleep must end tripped in well under 3 s.
        The old blocking sleep would have waited the full 3 s."""
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            run_dir = runs_dir / "sleep-kill"
            timer = threading.Timer(
                0.3, lambda: (run_dir.mkdir(parents=True, exist_ok=True),
                              (run_dir / "KILL").write_text("test\n")))
            timer.start()
            try:
                start = time.monotonic()
                summary = run_agent(
                    load_config(), cycles=600, runs_dir=runs_dir,
                    run_id="sleep-kill", pace=3.0,
                )
                elapsed = time.monotonic() - start
            finally:
                timer.cancel()
            self.assertTrue(summary.kill_tripped)
            self.assertLess(elapsed, 2.5)


if __name__ == "__main__":
    unittest.main()
