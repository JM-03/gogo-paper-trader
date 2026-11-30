"""Tests for the risk gate (v0.2.8, U61 in v0.2.16).

The gate judges outside proposals with the same twelve policy checks
the live agent runs. It never executes anything: these tests lock the
approve / shrink / veto behaviour and the CLI exit codes.

U61: ``evaluate()`` is the single choke point every order flows
through (live agent, backtest, CLI) — these tests lock that it
returns exactly the engine's verdicts, and that the CLI appends
every verdict to a hash-chained audit log the caller cannot skip.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from agent.config import load_config
from agent.gate import evaluate, gate_main, judge, parse_proposal, parse_view
from agent.kill import KillSwitch
from agent.policy import PolicyEngine
from agent.trace import verify_trace

ROOT = Path(__file__).resolve().parents[1]


def _proposal(**overrides) -> dict:
    base = {
        "symbol": "BTC/USD",
        "side": "long",
        "entry": 50000.0,
        "stop": 49000.0,
        "target": 51500.0,
        "atr": 800.0,
        "current_price": 50000.0,
        "size": 0.002,
        "win_prob": 0.55,
        "thesis": "EMA fast above slow, ADX 24, pullback to support.",
        "invalidation": "Daily close below 49,000 breaks the setup.",
        "edge": ["Trend + momentum agree on the 15m bars."],
        "debate_agrees": True,
        "debate_has_bear_case": True,
    }
    base.update(overrides)
    return base


class TestGate(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config.yaml")

    def test_sensible_proposal_approved_whole(self):
        verdict = judge(_proposal(), {"equity": 10000.0}, self.config)
        self.assertTrue(verdict.approved)
        self.assertEqual(verdict.rule_id, "APPROVED")
        self.assertEqual(verdict.size, 0.002)

    def test_oversized_proposal_shrunk_not_vetoed(self):
        verdict = judge(_proposal(size=0.02), {"equity": 10000.0}, self.config)
        self.assertTrue(verdict.approved)
        # Position cap: 2% of $10,000 = $200 / $50,000 = 0.004.
        self.assertLess(verdict.size, 0.02)
        self.assertAlmostEqual(verdict.size, 0.004)
        self.assertIn("position cap", verdict.reason)

    def test_no_thesis_vetoed(self):
        verdict = judge(
            _proposal(thesis="", invalidation="", edge=[]),
            {"equity": 10000.0}, self.config,
        )
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "MISSING_THESIS")

    def test_negative_ev_vetoed(self):
        verdict = judge(_proposal(win_prob=0.10), {"equity": 10000.0}, self.config)
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "EV_NEGATIVE")

    def test_stale_data_vetoed(self):
        verdict = judge(
            _proposal(), {"equity": 10000.0, "data_stale": True}, self.config,
        )
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "BAD_DATA")

    def test_cool_off_vetoed(self):
        verdict = judge(
            _proposal(),
            {"equity": 10000.0, "current_tick": 50, "cool_off_until_tick": 100},
            self.config,
        )
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "COOL_OFF")

    def test_latched_run_vetoes_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "latched"
            KillSwitch(run_dir).trip("file", "test latch", 1)
            verdict = judge(_proposal(), {"equity": 10000.0}, self.config,
                            run_dir=run_dir)
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "KILL_LATCHED")

    def test_unlatched_run_dir_does_not_veto(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "clean"
            verdict = judge(_proposal(), {"equity": 10000.0}, self.config,
                            run_dir=run_dir)
        self.assertTrue(verdict.approved)

    def test_missing_required_field_raises(self):
        bad = _proposal()
        del bad["stop"]
        with self.assertRaises(ValueError):
            parse_proposal(bad)

    def test_bad_side_raises(self):
        with self.assertRaises(ValueError):
            parse_proposal(_proposal(side="sideways"))

    def test_evaluate_is_the_same_engine(self):
        """U61: evaluate() returns exactly the PolicyEngine verdicts
        — the gate adds no second opinion of its own."""
        engine = PolicyEngine(self.config)
        cases = [
            (_proposal(), {"equity": 10000.0}),
            (_proposal(size=0.02), {"equity": 10000.0}),
            (_proposal(thesis="", invalidation="", edge=[]),
             {"equity": 10000.0}),
            (_proposal(win_prob=0.10), {"equity": 10000.0}),
            (_proposal(), {"equity": 10000.0, "data_stale": True}),
        ]
        for proposal_data, portfolio_data in cases:
            proposal = parse_proposal(proposal_data)
            view = parse_view(portfolio_data, False)
            a = evaluate(proposal, view, self.config)
            b = engine.check(proposal, view)
            self.assertEqual((a.approved, a.rule_id, a.size),
                             (b.approved, b.rule_id, b.size))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            audit = tmp / "audit.jsonl"
            ok_file = tmp / "ok.json"
            ok_file.write_text(json.dumps({
                "proposal": _proposal(),
                "portfolio": {"equity": 10000.0},
            }), encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(ok_file)]), 0)
            veto_file = tmp / "veto.json"
            veto_file.write_text(json.dumps({
                "proposal": _proposal(thesis="", invalidation="", edge=[]),
                "portfolio": {"equity": 10000.0},
            }), encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(veto_file)]), 2)
            bad_file = tmp / "bad.json"
            bad_file.write_text("{not json", encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(bad_file)]), 1)

    def test_cli_writes_audit_log(self):
        """U61: every CLI verdict — approved AND vetoed — lands in
        the hash-chained audit log, in order, with the caller named."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            audit = tmp / "audit.jsonl"
            ok_file = tmp / "ok.json"
            ok_file.write_text(json.dumps({
                "proposal": _proposal(),
                "portfolio": {"equity": 10000.0, "current_tick": 7},
            }), encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(ok_file)]), 0)
            veto_file = tmp / "veto.json"
            veto_file.write_text(json.dumps({
                "proposal": _proposal(thesis="", invalidation="", edge=[]),
                "portfolio": {"equity": 10000.0, "current_tick": 8},
            }), encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(veto_file)]), 2)
            ok, seq, _ = verify_trace(audit)
            self.assertTrue(ok)
            self.assertEqual(seq, 2)
            events = [json.loads(line) for line in
                      audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([e["type"] for e in events], ["gate", "gate"])
            self.assertEqual([e["ts"] for e in events], [7, 8])
            first, second = events[0]["data"], events[1]["data"]
            self.assertEqual(first["caller"], "external")
            self.assertEqual(first["symbol"], "BTC/USD")
            self.assertTrue(first["approved"])
            self.assertEqual(first["rule"], "APPROVED")
            self.assertFalse(second["approved"])
            self.assertEqual(second["rule"], "MISSING_THESIS")

    def test_cli_default_audit_log_path(self):
        """U61: with no --audit-log, the CLI writes to
        runs/gate-audit/trace.jsonl under the working directory."""
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            try:
                os.chdir(tmp)
                ok_file = Path(tmp) / "ok.json"
                ok_file.write_text(json.dumps({
                    "proposal": _proposal(),
                    "portfolio": {"equity": 10000.0},
                }), encoding="utf-8")
                self.assertEqual(
                    gate_main(["--config", str(ROOT / "config.yaml"),
                               "--file", str(ok_file)]), 0)
                audit = Path(tmp) / "runs" / "gate-audit" / "trace.jsonl"
                self.assertTrue(audit.exists())
                ok, seq, _ = verify_trace(audit)
                self.assertTrue(ok)
                self.assertEqual(seq, 1)
            finally:
                os.chdir(cwd)

    def test_audit_log_tamper_is_detectable(self):
        """U61: editing one audit line breaks the chain — a caller
        cannot rewrite a veto into an approval after the fact."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            audit = tmp / "audit.jsonl"
            ok_file = tmp / "ok.json"
            ok_file.write_text(json.dumps({
                "proposal": _proposal(thesis="", invalidation="", edge=[]),
                "portfolio": {"equity": 10000.0},
            }), encoding="utf-8")
            self.assertEqual(
                gate_main(["--config", str(ROOT / "config.yaml"),
                           "--audit-log", str(audit),
                           "--file", str(ok_file)]), 2)
            lines = audit.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            tampered = json.loads(lines[0])
            tampered["data"]["approved"] = True
            tampered["data"]["rule"] = "APPROVED"
            audit.write_text(json.dumps(tampered, sort_keys=True) + "\n",
                             encoding="utf-8")
            ok, _, _ = verify_trace(audit)
            self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
