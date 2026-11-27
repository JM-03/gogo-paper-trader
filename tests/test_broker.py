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
        trades = self.broker.close_all(50500.0, tick=2, reason="kill-exit")
        self.assertEqual(len(trades), 2)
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


if __name__ == "__main__":
    unittest.main()
