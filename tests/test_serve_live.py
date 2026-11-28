"""serve-live tests: host/port resolution, demo loop, public bind."""

import os
import tempfile
import threading
import unittest
from argparse import Namespace
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from agent.__main__ import _demo_loop, _resolve_serve
from agent.config import load_config
from agent.serve import make_handler


class TestResolveServe(unittest.TestCase):
    def setUp(self):
        self._old = {k: os.environ.get(k) for k in ("PORT", "HOST")}
        os.environ.pop("PORT", None)
        os.environ.pop("HOST", None)

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_defaults(self):
        host, port = _resolve_serve(Namespace(host=None, port=None))
        self.assertEqual((host, port), ("127.0.0.1", 8000))

    def test_env_vars(self):
        os.environ["PORT"] = "8904"
        os.environ["HOST"] = "0.0.0.0"
        host, port = _resolve_serve(Namespace(host=None, port=None))
        self.assertEqual((host, port), ("0.0.0.0", 8904))

    def test_flags_beat_env(self):
        os.environ["PORT"] = "8904"
        host, port = _resolve_serve(Namespace(host="127.0.0.1", port=9000))
        self.assertEqual((host, port), ("127.0.0.1", 9000))


class TestDemoLoop(unittest.TestCase):
    def test_one_short_run_creates_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            _demo_loop(load_config(), tmp, cycles=5, pace=0.0,
                       cooldown=0.0, max_runs=1)
            run_dirs = [d for d in Path(tmp).iterdir() if d.is_dir()]
            self.assertEqual(len(run_dirs), 1)
            trace = run_dirs[0] / "trace.jsonl"
            self.assertTrue(trace.exists())
            text = trace.read_text(encoding="utf-8")
            self.assertIn("run_start", text)


class TestPublicBind(unittest.TestCase):
    def test_dashboard_answers_on_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), make_handler(Path(tmp)))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{port}/risk/status",
                             timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("no runs yet", resp.read().decode("utf-8"))
            finally:
                server.shutdown()
                server.server_close()

    def test_positions_table_names_the_symbol(self):
        # Two-symbol portfolio: a row that does not say which symbol
        # it is would be ambiguous (a 2732 entry is ETH, 43745 is BTC).
        from agent.serve import render_dashboard

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run-1"
            run_dir.mkdir()
            (run_dir / "status.json").write_text(
                '{"run_id": "run-1", "tick": 212, "price": 44025.0,'
                ' "equity": 10008.17, "pnl": 8.17, "trades_opened": 5,'
                ' "blocked_injections": 1, "kill_tripped": false,'
                ' "kill_reason": "",'
                ' "positions": [{"symbol": "ETH/USD", "side": "short",'
                ' "size": 0.0731, "entry": 2732, "stop": 2790,'
                ' "target": 2658}]}',
                encoding="utf-8",
            )
            (run_dir / "trace.jsonl").write_text("", encoding="utf-8")
            page = render_dashboard(Path(tmp))
        self.assertIn("<th>Symbol</th>", page)
        self.assertIn("ETH/USD", page)


if __name__ == "__main__":
    unittest.main()
