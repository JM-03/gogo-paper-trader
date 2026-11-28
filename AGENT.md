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
- Optional LLM: **Google Gemini, free tier** (`GEMINI_API_KEY`), used
  only to write a one-line plain-language rationale for a trade the rules
  already decided. If no key is set, the agent runs identically and the
  rationale field says `rationale: (rule-based, no LLM)`.
- A judge needs no key and no network: mock mode is the default.

## Stack

Python 3.11+, standard library only. No framework, no dependencies to
install. Runs on any machine with Python 3.11+.

## What the LLM does

- Narrates a trade rationale in plain language (optional, cosmetic).

## What the LLM does NOT do

- It never sizes a trade, never approves an order, never overrides a
  limit, and never touches the kill switch. There is no code path from
  the LLM to any of those. Sizing and limits live in `agent/policy.py`,
  which the LLM cannot call or influence.

## Tools (allowlist — the agent can call nothing else)

- `read_market` — simulated price feed + news text feed (untrusted input)
- `place_paper_order` / `cancel_paper_order` — virtual broker, via the
  policy engine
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
circuit breaker (5% session loss → exit all), anti-martingale (halve
size after 2 consecutive losses), max hold 60 bars (a position that
outlives its thesis closes, reason "hold-limit"). Stops survive a
crash: positions are persisted to disk on every fill, and on restart
the agent replays the bars it missed — a stop touched while the
process was dead still fires at the persisted stop price (U42).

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
code, not in prompts — the LLM only writes the captions.
