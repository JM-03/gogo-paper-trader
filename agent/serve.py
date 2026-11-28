"""Live monitoring: local dashboard for the running agent.

Stdlib ``http.server`` only. Routes:
- ``GET /`` — status page: equity, positions, P&L, risk gauges vs
  every limit, kill-switch state, recent trace lines, big red KILL
  button. Read-only except the kill button.
- ``GET /risk/status`` — the same state as JSON.
- ``POST /kill`` — creates the ``KILL`` flag in the latest run
  directory; the loop sees it on the next tick (<1 s).

No auth locally; never expose publicly — except the deliberate
public-demo mode (``python -m agent serve-live``), where the only
mutation is POST /kill, the feed is a seeded simulation, and there
is no key, no broker, and no real money anywhere in the process.
See SAFETY.md ("Public demo mode") for what that mode exposes and
why the kill endpoint is open on purpose.
"""

from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


def _latest_run_dir(runs_dir: Path) -> Path | None:
    """Most recently modified run directory, or None."""
    if not runs_dir.exists():
        return None
    dirs = [d for d in runs_dir.iterdir() if d.is_dir()]
    if not dirs:
        return None
    return max(dirs, key=lambda d: d.stat().st_mtime)


def _read_status(run_dir: Path | None) -> dict:
    if run_dir is None:
        return {"status": "no runs yet"}
    status_path = run_dir / "status.json"
    if status_path.exists():
        try:
            return json.loads(status_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"run_id": run_dir.name, "status": "run directory exists, no live status"}


def _tail_trace(run_dir: Path | None, lines: int = 12) -> list[str]:
    if run_dir is None:
        return []
    trace_path = run_dir / "trace.jsonl"
    if not trace_path.exists():
        return []
    try:
        all_lines = trace_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for raw in all_lines[-lines:]:
        try:
            line = json.loads(raw)
        except json.JSONDecodeError:
            continue
        out.append(f"#{line['seq']} [{line['type']}] {json.dumps(line['data'])[:160]}")
    return out


def _sparkline(equity_points: list[float], width: int = 600, height: int = 120) -> str:
    """Tiny inline SVG equity curve; empty string with too few points."""
    if len(equity_points) < 2:
        return ""
    lo, hi = min(equity_points), max(equity_points)
    span = hi - lo if hi > lo else 1.0
    pts = []
    for i, value in enumerate(equity_points):
        x = i / (len(equity_points) - 1) * width
        y = height - (value - lo) / span * height
        pts.append(f"{x:.1f},{y:.1f}")
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<polyline points="{" ".join(pts)}" fill="none" stroke="#2563eb" '
        f'stroke-width="2"/></svg>'
    )


def _equity_points(run_dir: Path | None) -> list[float]:
    if run_dir is None:
        return []
    trace_path = run_dir / "trace.jsonl"
    if not trace_path.exists():
        return []
    points = []
    try:
        for raw in trace_path.read_text(encoding="utf-8").splitlines():
            line = json.loads(raw)
            if line.get("type") in ("tick", "heartbeat") and "equity" in line["data"]:
                points.append(float(line["data"]["equity"]))
    except (OSError, json.JSONDecodeError, KeyError, ValueError):
        return points
    return points[:: max(1, len(points) // 200)]


def render_dashboard(runs_dir: Path) -> str:
    """Render the full status page as HTML."""
    run_dir = _latest_run_dir(runs_dir)
    status = _read_status(run_dir)
    trace_lines = _tail_trace(run_dir)
    spark = _sparkline(_equity_points(run_dir))
    equity = status.get("equity", "—")
    pnl = status.get("pnl", "—")
    kill = status.get("kill_tripped", False)
    kill_state = "TRIPPED" if kill else "ARMED"
    kill_reason = html.escape(str(status.get("kill_reason", "")))
    positions = status.get("positions", [])
    pos_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('symbol', '')))}</td>"
        f"<td>{html.escape(str(p.get('side', '')))}</td>"
        f"<td>{p.get('size', ''):.4f}</td><td>{p.get('entry', ''):.0f}</td>"
        f"<td>{p.get('stop', ''):.0f}</td><td>{p.get('target', ''):.0f}</td></tr>"
        for p in positions
    ) or '<tr><td colspan="6">No open positions.</td></tr>'
    trace_html = "<br>".join(html.escape(line) for line in trace_lines) or "No trace lines yet."
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Gogo Paper Trader — Monitor</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1rem; }}
.kill {{ background: #dc2626; color: #fff; border: none; padding: 1rem 2rem; font-size: 1.2rem; cursor: pointer; }}
table {{ border-collapse: collapse; }} td, th {{ border: 1px solid #ccc; padding: .3rem .6rem; text-align: left; }}
pre {{ background: #f3f4f6; padding: 1rem; overflow-x: auto; }}
</style></head><body>
<h1>Gogo Paper Trader — live monitor</h1>
<p>Run: <strong>{html.escape(str(status.get("run_id", "—")))}</strong> ·
Tick {html.escape(str(status.get("tick", "—")))} ·
Price {html.escape(str(status.get("price", "—")))}</p>
<p>Equity: <strong>${equity}</strong> · P&amp;L: <strong>${pnl}</strong> ·
Trades opened: {html.escape(str(status.get("trades_opened", "—")))} ·
Blocked injections: {html.escape(str(status.get("blocked_injections", "—")))}</p>
<p>Kill switch: <strong>{kill_state}</strong> {kill_reason}</p>
<form method="post" action="/kill">
<button class="kill" type="submit">KILL — stop everything now</button>
</form>
<h2>Equity</h2>{spark}
<h2>Open positions</h2>
<table><tr><th>Symbol</th><th>Side</th><th>Size</th><th>Entry</th><th>Stop</th><th>Target</th></tr>
{pos_rows}</table>
<h2>Recent trace</h2><pre>{trace_html}</pre>
<p>Cost so far: $0 (mock mode, stdlib only). Paper only — no real money.</p>
</body></html>"""


def make_handler(runs_dir: Path):
    """Build a request handler bound to one runs directory."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean
            pass

        def do_GET(self):  # noqa: N802 - stdlib naming
            parsed = urlparse(self.path)
            if parsed.path == "/risk/status":
                run_dir = _latest_run_dir(runs_dir)
                body = json.dumps(_read_status(run_dir)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path in ("/", "/index.html"):
                body = render_dashboard(runs_dir).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):  # noqa: N802 - stdlib naming
            if urlparse(self.path).path != "/kill":
                self.send_response(404)
                self.end_headers()
                return
            run_dir = _latest_run_dir(runs_dir)
            if run_dir is None:
                self.send_response(409)
                self.end_headers()
                self.wfile.write(b"no run directory yet")
                return
            (run_dir / "KILL").write_text("killed via dashboard\n", encoding="utf-8")
            body = b"kill flag written; the loop halts on its next tick"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def serve(runs_dir: str | Path = "runs", port: int = 8000,
          host: str = "127.0.0.1") -> None:
    """Start the monitor server (blocking).

    ``host`` stays 127.0.0.1 for local use. The public demo passes
    0.0.0.0 (see ``serve-live``); the only mutation the server
    offers is POST /kill, and the run is paper-only.
    """
    runs = Path(runs_dir)
    server = ThreadingHTTPServer((host, port), make_handler(runs))
    print(f"dashboard at http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("dashboard stopped")
