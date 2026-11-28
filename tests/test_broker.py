"""Broker tests: fills, fees, slippage, equity math."""

import unittest

from agent.broker import PaperBroker


class TestPaperBroker(unittest.TestCase):
    def setUp(self):
        self.broker = PaperBroker(starting_equity=10000.0, fee_bps=10.0, slippage_atr=0.1)

    def test_starts_flat(self):
        self.assertEqual(self.broker.cash, 10000.0)
        self.assertEqual(self.broker.equity(50000.0), 10000.0)
        self.assertEqual(self.broker.positions, [])

    def test_open_charges_fee_and_slippage(self):
        fill = self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                         49000.0, 51500.0, tick=1, atr=1000.0)
        # Long fill price = 50000 + 0.1 * 1000 = 50100; fee = 0.05*50100*0.001.
        self.assertAlmostEqual(fill.price, 50100.0)
        self.assertAlmostEqual(fill.fee, 2.505, places=3)
        self.assertAlmostEqual(self.broker.cash, 10000.0 - 2.505, places=3)
        self.assertEqual(len(self.broker.positions), 1)

    def test_short_fill_slips_down(self):
        fill = self.broker.open_position("BTC/USD", "short", 0.05, 50000.0,
                                         51000.0, 48500.0, tick=1, atr=1000.0)
        self.assertAlmostEqual(fill.price, 49900.0)

    def test_equity_marks_to_market(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        # Entry 50100; price 51000 -> unrealised +0.05*900 = +45.
        self.assertAlmostEqual(self.broker.equity(51000.0), 10000.0 - 2.505 + 45.0, places=2)

    def test_close_realises_pnl_net_of_fee(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        pos = self.broker.positions[0]
        trade = self.broker.close_position(pos, 51000.0, tick=2, reason="target")
        # Gross +0.05*(51000-50100)=+45; close fee 0.05*51000*0.001=2.55.
        self.assertAlmostEqual(trade.pnl, 45.0 - 2.55, places=2)
        self.assertEqual(self.broker.positions, [])
        self.assertEqual(len(self.broker.closed), 1)

    def test_stop_exit_on_low_touch(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        trades = self.broker.check_exits(high=50500.0, low=48900.0, tick=2)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].reason, "stop")
        self.assertLess(trades[0].pnl, 0)

    def test_target_exit_on_high_touch(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        trades = self.broker.check_exits(high=51600.0, low=50000.0, tick=2)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].reason, "target")

    def test_both_touched_in_one_bar_is_a_stop(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        trades = self.broker.check_exits(high=52000.0, low=48000.0, tick=2)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].reason, "stop")

    def test_close_all_empties_positions(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        self.broker.open_position("BTC/USD", "short", 0.05, 50000.0,
                                  51000.0, 48500.0, tick=1, atr=1000.0)
        trades, failed = self.broker.close_all(50500.0, tick=2, reason="kill-exit")
        self.assertEqual(len(trades), 2)
        self.assertEqual(failed, [])
        self.assertEqual(self.broker.positions, [])

    def test_invalid_side_rejected(self):
        with self.assertRaises(ValueError):
            self.broker.open_position("BTC/USD", "sideways", 0.05, 50000.0,
                                      49000.0, 51500.0, tick=1, atr=1000.0)

    def test_deployed_and_portfolio_risk(self):
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        self.assertAlmostEqual(self.broker.deployed(50000.0), 2500.0)
        # Risk = |50100 - 49000| * 0.05 = 55.
        self.assertAlmostEqual(self.broker.portfolio_risk(), 55.0)

    def test_idempotent_replay_opens_once(self):
        # U32: executing the same decision twice must not open a
        # second position or charge a second fee.
        args = ("BTC/USD", "long", 0.05, 50000.0, 49000.0, 51500.0)
        first = self.broker.open_position(*args, tick=1, atr=1000.0)
        second = self.broker.open_position(*args, tick=1, atr=1000.0)
        self.assertFalse(first.replay)
        self.assertTrue(second.replay)
        self.assertEqual(second.idempotency_key, first.idempotency_key)
        self.assertEqual(len(self.broker.positions), 1)
        self.assertEqual(len(self.broker.fills), 1)
        self.assertAlmostEqual(self.broker.cash, 10000.0 - first.fee, places=3)

    def test_double_close_rejected(self):
        # U33: a closed position can never be closed again.
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        pos = self.broker.positions[0]
        self.broker.close_position(pos, 51000.0, tick=2, reason="target")
        with self.assertRaises(ValueError):
            self.broker.close_position(pos, 51000.0, tick=3, reason="target")

    def test_ledger_check_clean_after_trades(self):
        # U30: journal and live state agree after opens and closes.
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        self.broker.open_position("BTC/USD", "short", 0.05, 50000.0,
                                  51000.0, 48500.0, tick=1, atr=1000.0)
        self.broker.check_exits(high=51600.0, low=50000.0, tick=2)
        self.assertIsNone(self.broker.ledger_check(51000.0))

    def test_ledger_check_catches_cash_drift(self):
        # U30/U34: a cash mutation with no journal entry is caught.
        self.broker.open_position("BTC/USD", "long", 0.05, 50000.0,
                                  49000.0, 51500.0, tick=1, atr=1000.0)
        self.broker.cash += 50.0  # simulate a bookkeeping bug
        divergence = self.broker.ledger_check(50000.0)
        self.assertIsNotNone(divergence)
        assert divergence is not None
        self.assertAlmostEqual(divergence["cash_diff"], -50.0, places=2)


if __name__ == "__main__":
    unittest.main()
