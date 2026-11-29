# data/ — offline historical replays

Files here are static inputs for `--feed-csv`. The agent reads them
from disk and never touches the network.

- `btc_eth_crash.csv` — 577 rows, 15-minute candles, BTC/USD +
  ETH/USD, 1–7 Aug 2024 (the flash crash: BTC $65,538 → $49,733,
  ETH $3,237 → $2,189). Columns: `ts` (unix seconds), `btc`, `eth`
  (close prices). Source: Binance public klines
  (data-api.binance.vision, no key), fetched once by the author on
  29 Nov 2026. Only close prices are used; the feed rebuilds its own
  10-tick bars from them, exactly like the seeded feed.
