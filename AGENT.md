# AGENT.md — Gogo Paper Trader

## Model

- Primary decision-maker: **deterministic rules, no LLM**. EMA trend +
  ADX filter + ATR stops, ported from a verified MT5 EA (EMA/ADX/ATR,
  0.5% risk) and an AgentPit paper-trading playbook (probability before
  price, edge threshold, 1–2% sizing, skip is valid).
- Two-symbol portfolio: **BTC/USD + ETH/USD**, one deterministic seeded
  feed each (seed + index). The same rules run per symbol; the
  portfolio-level caps (max deployed 30%, total risk 2%, max 3 open
  positions) span symbols, and at most one position is open per symbol
  at a time.
- No LLM anywhere in the agent: there is no API key and no model
  output in any decision path. The trade rationale is rule-based
  text (bull/bear notes written from trend, volatility and news by
  code). A judge needs no key and no network: the default seeded
  mode is fully offline. The opt-in live mode (`--feed-live`) polls
  public endpoints (Binance Vision klines first, Coinbase candles
  as fallback, keyless, stdlib urllib only) for real prices — still
  paper money, still every policy check and the kill switch in
  force.

## Stack

Python 3.11+, standard library only. No framework, no dependencies to
install. Runs on any machine with Python 3.11+.

## What the rationale is

- Rule-based text: a bull note and a bear note written from trend,
  volatility and news by code (optional, cosmetic).

## What no model does here

- There is no model call in the codebase at all — no sizing, no
  approval, no override, no kill-switch influence, because there is
  no model to call. The only path to an order runs through
  `agent/policy.py`, so no outside opinion — human or model — can
  approve an order the code rejects.

## Tools (allowlist — the agent can call nothing else)

- `read_market` — simulated price feed + news text feed (untrusted input)
- `place_paper_order` — virtual broker, via the policy engine
  (there is no cancel-order tool: fills are immediate, and open
  positions close through the broker, never through a tool call)
- `write_log` — append to the trace
- `report_status` — dashboard state

No shell, no arbitrary network, no email/message sending, no real-money
tool exists in the codebase.

## Autonomy loop

tick → perceive → debate (bull vs bear note, rule-based) → trader
proposes → risk team (policy engine) vetoes or approves → act (or skip)
→ log → monitor → stop (halt / kill / budget / human reset required).

Stop conditions: daily loss ≥2% (halt for the day), drawdown ≥5%
(kill, latched), 20 trades (budget exhausted), 3 blocked injections /
5 bad ticks / 3 policy rejections (auto-trip), or any manual kill layer.
Plus: volatility kill (>2.5σ), stale-data guard (120 s), session
circuit breaker (5% session loss → block new entries), anti-martingale (halve
size after 2 consecutive losses), max hold 60 bars (a position that
outlives its thesis closes, reason "hold-limit"). Stops survive a
crash: positions are persisted to disk on every fill, and on restart
the agent replays the bars it missed — a stop touched while the
process was dead still fires at the persisted stop price (U42).

## Architecture contract — decision/risk vs executor

Three layers, one direction only. The decision layer may propose; the
risk layer may veto; the executor may only execute what survived both.
Nothing below ever calls upward.

- **Decision** (`agent/decide.py`): bull vs bear debate, rule-based,
  deterministic. It proposes a trade with size, stop and target — or
  proposes nothing. It never touches money, the broker, or the kill
  switch.
- **Risk** (`agent/gate.py`, the single entry point — U61): 12 ordered
  hard checks, kill first, fail-closed. Every order in the system —
  the live agent's, the backtest's, and any outside caller's — is
  judged through `gate.evaluate()`, one decision function. It
  approves or vetoes a proposal and nothing else. It never opens a
  position itself. Every external verdict is appended to a
  hash-chained audit log (`runs/gate-audit/trace.jsonl`) by the gate
  itself, so a caller cannot hide a veto; the live agent's verdicts
  live in its run trace in the same format.
- **Executor** (`agent/broker.py`, `agent/feed.py`): the paper broker
  and the price feed. The broker's interface is the contract a real
  broker must implement to replace it — `open_position`,
  `close_position`, `check_exits`, `equity`, `ledger_check` — and the
  feed's is `tick()` returning a price + bar. Swap the executor and
  every policy rule, every kill layer and every trace line still
  applies unchanged, because none of them know the broker is paper.
  That is the whole point of the firewall framing: the gate is
  broker-agnostic by construction, and the paper broker is the
  demonstration, not the product.

## Decision rules (adopted from the best repos, written fresh here)

Every proposed trade must carry: a thesis + invalidation (what would
prove it wrong — missing = NO-GO), an edge explained in ≤5 sentences
(missing = NO-GO), and EV after costs (EV in R minus 0.05, minus fees
and slippage; EV ≤ 0 = NO-GO). Two independent yeses: the signal AND
the debate must point the same way; a neutral/split debate, or a debate
with no real bear case, halves the size. Sizing = min(0.5%-risk rule,
quarter-Kelly); Kelly ≤ 0 = NO-GO. The risk ratchet is enforced in
code and property-tested (U43): the engine can only block or shrink —
an approved size never exceeds the proposed size, on any path; a
rejected order carries size zero. Cool-off: no trades for 24 h after
3 losses in a row. Fail closed on bad data: missing entry/stop/targets/
ATR, or a stale last bar = NO-GO. Past calls are scored against later
bars in the journal (Target 1 before stop = win); after 20 resolved
calls the judge's probability is scaled down by hit rate / predicted
rate, only ever down.

## How to explain it in one sentence

A rule-based paper trader with its risk limits and off-switch built in
code, not in prompts — there is no model in the loop at all.
