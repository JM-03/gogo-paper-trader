"""Multi-symbol portfolio: the agent trades BTC/USD and ETH/USD.

One deterministic seeded feed per symbol (seed + index), one shared
paper broker, and portfolio-level caps (max deployed, total risk,
max positions) spanning symbols. One open position per symbol at a
time; a second position in the same symbol would only double one bet.
"""

import json
import tempfile
import unittest
from pathlib import Path

from agent.broker import PaperBroker
from agent.config import load_config
from agent.run import run_agent, score_run


class TestMultiSymbol(unittest.TestCase):
    def test_equity_uses_per_symbol_prices(self):
        broker = PaperBroker(starting_equity=10000.0)
        broker.open_position(
            symbol="BTC/USD", side="long", size=0.05, price=50000.0,
            stop=49000.0, target=51500.0, tick=10, atr=1000.0,
        )
        broker.open_position(
            symbol="ETH/USD", side="short", size=0.5, price=3000.0,
            stop=3100.0, target=2850.0, tick=20, atr=50.0,
        )
        # Cash after two fills: 10000 - fees (BTC 2.505 + ETH 1.4975).
        # BTC long at 51000: +0.05 * (51000 - 50100) = +45.
        # ETH short at 2900: +0.5 * (2995 - 2900) = +47.50.
        # (Fill prices include slippage: BTC 50100, ETH 2995.)
        equity = broker.equity({"BTC/USD": 51000.0, "ETH/USD": 2900.0})
        self.assertAlmostEqual(equity, 9995.9975 + 45.0 + 47.5, places=6)
        # A single price still works (single-symbol runs and old tests).
        self.assertAlmostEqual(
            broker.equity(51000.0),
            9995.9975 + 0.05 * (51000.0 - 50100.0) + 0.5 * (2995.0 - 51000.0),
            places=6,
        )
        deployed = broker.deployed({"BTC/USD": 51000.0, "ETH/USD": 2900.0})
        self.assertAlmostEqual(deployed, 0.05 * 51000.0 + 0.5 * 2900.0, places=6)

    def test_default_run_trades_both_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(load_config(), cycles=600, runs_dir=tmp)
            self.assertGreater(summary.trades_opened, 0)
            run_dir = Path(tmp) / summary.run_id
            bars = json.loads((run_dir / "bars.json").read_text(encoding="utf-8"))
            self.assertEqual(set(bars.keys()), {"BTC/USD", "ETH/USD"})
            events = [
                json.loads(line)
                for line in (run_dir / "trace.jsonl").read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            fills = [e for e in events if e["type"] == "fill"]
            symbols = {f["data"].get("symbol") for f in fills}
            self.assertIn("BTC/USD", symbols)
            self.assertIn("ETH/USD", symbols)
            decisions = [e for e in events if e["type"] == "decision"]
            self.assertTrue(all("symbol" in d["data"] for d in decisions))
            # Scoring resolves each call against its own symbol's bars.
            scored = score_run(run_dir)
            self.assertEqual(scored["calls"], summary.trades_opened)
            self.assertGreater(scored["resolved"], 0)

    def test_score_run_reads_old_single_symbol_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "old-run"
            run_dir.mkdir()
            bars = [
                {"high": 51000.0, "low": 49000.0, "close": 50500.0}
                for _ in range(30)
            ]
            (run_dir / "bars.json").write_text(
                json.dumps(bars), encoding="utf-8"
            )
            trace_lines = [
                {
                    "seq": 1, "ts": 10, "run_id": "old-run",
                    "type": "decision",
                    "data": {
                        "side": "long", "entry": 50000.0, "stop": 49000.0,
                        "target": 51500.0, "win_prob": 0.6, "bar_index": 5,
                        "approved": True,
                    },
                }
            ]
            (run_dir / "trace.jsonl").write_text(
                "\n".join(json.dumps(line) for line in trace_lines) + "\n",
                encoding="utf-8",
            )
            scored = score_run(run_dir)
            self.assertEqual(scored["calls"], 1)


if __name__ == "__main__":
    unittest.main()
