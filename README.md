# trade-algo-v2

## Goal
Paper-trade the Scalp City 0DTE scalping system: 1-min VWAP / 50-EMA / opening-range-breakout signals on QQQ, SPY, IWM, with ATR exits and hard daily risk guardrails. Max 5 concurrent "worker" positions.

## Macro steps
1. Pull 1-min bars per symbol during market hours (Tradier, sandbox = paper).
2. On each closed bar check three triggers: candle close across VWAP, close across the 50 EMA, close outside the first-15-min range (up = call, down = put).
3. Filters: skip VWAP crosses when 9/21 EMAs are squeezed together; cooldown between trades per symbol.
4. Buy 0DTE ATM call/put; size so a 1x ATR adverse move risks ~$313.
5. Exit at 1.5x ATR target or 1.0x ATR stop; halt for the day at +$500 or -$1,000; force-flat everything at 15:45 ET.

## Free tier (no subscription)
- Alpaca paper trading is free: signup at alpaca.markets, paper API keys, no subscription. Paper accounts support options.
- `DATA_SOURCE=alpaca BROKER=alpaca python bot.py` paper-trades for free (fill the two env vars first).
- `DATA_SOURCE=alpaca python fetch_history.py QQQ 2026-09-01 2026-10-03` pulls free 1-min bars (15-min delayed + full history), then `python backtest.py data/QQQ_1min.csv` replays the strategy.
- Honest limit: free data is ~15-min delayed, so live 1-min scalping needs paid real-time data. Validate free, pay only if the backtest earns it.
- Tradier moved behind a subscription (Oct 2026) — adapter kept for later, not the free path.

## Live paper trading
- On the droplet: `bash ~/trade-algo-v2/deploy/run_live.sh` (needs ALPACA_API_KEY/SECRET exported; pulls latest code, runs in background, logs to live.log).
- Watch: `tail -f ~/trade-algo-v2/live.log`
- Status anytime: `~/trade-algo-v2/.venv/bin/python ~/trade-algo-v2/status.py` — bot state + Alpaca paper equity/positions/recent fills + ledger-vs-fill reconciliation. Paste it in chat for a read.
- Stop: `pkill -f trade-algo-v2/bot.py`
- The bot warns in the log if market data is >5 min stale (free tier may be delayed — paper results then prove plumbing, not edge).
- Fail-safe: if the freshest 1-min bar is older than 30 min (free tier runs ~15-min delayed), new entries are blocked until data recovers; exits and the 15:45 ET flatten still run. `stale_data` in state.json shows it.
- Restart-safe: on startup the bot re-adopts open 0DTE positions from the broker (same-day expiry, strategy symbols only), so a crash or reboot can't orphan positions — ATR exits and the flatten still fire for them. Recovered legs carry a `recovered` flag in state.json.

## Versions
- v2.19: ledger symbol x weekday cross summary — status.py now also cuts ledger expectancy by (symbol, weekday of exit) pair, ordered by symbol then Mon-Sun, because by_symbol pools every weekday on an underlying and by_weekday pools every underlying on a weekday, so neither shows whether a weekday effect is broad or just one underlying misbehaving that day (a Monday gap that hurts noisy IWM and leaves QQQ alone reads as a small dip in both pooled cuts); exits with no usable or impossible date are excluded (exactly the undated set, no separate counter). Test suite grows to 77 tests. Reporting only; no trading or guard behavior changes.
- v2.18: ledger symbol x signal cross summary — status.py now also cuts ledger expectancy by (symbol, entry signal) pair, reusing the by_signal entry pairing, because by_symbol pools every trigger on an underlying and by_signal pools every underlying a trigger fired on, so neither shows whether a trigger works on QQQ and fails on IWM (the three underlyings are not interchangeable: QQQ most trend-prone, SPY broadest, IWM noisiest); exits with no paired entry are excluded (exactly the unsignaled set, no separate counter) and a missing entry reason buckets under "SYMBOL / ?". Test suite grows to 69 tests. Reporting only; no trading or guard behavior changes.
- v2.17: ledger entry-hour summary — status.py now also cuts ledger expectancy by ET hour of entry (from the paired entry record), because every earlier time cut groups an exit by when it closed and the 15:45 flatten makes exit hour say when a trade ended, not when the system chose to take it — opening-drive entries at 09:xx fire on fresh range/VWAP information while 14:xx entries chase a move with theta at its steepest; exits with no paired entry or no usable entry hour are flagged instead of bucketed, tracked separately from untimed (exit-time) exits. Test suite grows to 60 tests. Reporting only; no trading or guard behavior changes.
- v2.16: ledger weekday summary — status.py now also cuts ledger expectancy by weekday of exit (Mon-Sun, from the exit's ET date), because by_day lists each date alone and the day aggregates pool all dates, so neither shows whether the weekday itself matters — Monday trades open after a two-day news gap and Friday trades carry weekend-avoidance pressure into the flatten, while midweek is the plainest regime; undated exits are excluded (that set is exactly the undated count) and digit-shaped impossible dates are rejected instead of bucketed. Test suite grows to 52 tests. Reporting only; no trading or guard behavior changes.
- v2.15: ledger hold-time summary — status.py now also cuts ledger expectancy by holding period (0-4 / 5-14 / 15-29 / 30-59 / 60+ minutes from the paired entry to the exit) and reports mean / median / min / max hold, because every earlier cut groups an exit by when or why it closed or what opened it, and none uses how long the position was held — for a 0DTE scalper theta burns a position while it is held, so winners that exit in minutes vs losers that ride are invisible in the pooled expectancy; exits with no paired entry, an unparseable time, or a negative duration are flagged instead of bucketed. Test suite grows to 44 tests. Reporting only; no trading or guard behavior changes.
- v2.14: ledger per-signal summary — status.py now also cuts ledger expectancy by entry signal (vwap-cross / ema50-cross / orb-breakout, up and down), pairing each exit with the entry that opened it (per symbol, OCC match preferred, FIFO otherwise), because every earlier cut groups an exit by its exit reason, symbol, side, day, or hour and none of them answers which of the three triggers produced the trade; exits with no entry in the ledger are flagged instead of bucketed. Test suite grows to 36 tests. Reporting only; no trading or guard behavior changes.
- v2.13: ledger per-side summary — status.py now also cuts ledger expectancy by option side (CALL vs PUT, normalized from the `side` every exit already records), because every signal is directional and the reason/symbol/day/hour cuts all pool upside and downside breaks together; a missing side lands in "?" instead of a garbage bucket. Test suite grows to 27 tests. Reporting only; no trading or guard behavior changes.
- v2.12: ledger per-hour summary — status.py now also cuts ledger expectancy by ET hour of exit (opening hour vs midday vs the run into the 15:45 flatten), because a 0DTE scalper's morning and afternoon trades are different regimes that the reason/symbol/day cuts average together; exits with no usable time are flagged instead of bucketed, tracked separately from undated exits. Test suite grows to 21 tests. Reporting only; no trading or guard behavior changes.
- v2.11: ledger per-day summary — status.py now also reports the ledger cut by trading day (per-day stats plus winning/losing days, best/worst day, average day, and days whose final net reached the guard's +$500 target or -$1,000 loss limit), because the daily guard resets every morning and all-time averages hide the per-day shape it actually sees; exits with no usable date are flagged instead of bucketed. Test suite grows to 15 tests. Reporting only; no trading or guard behavior changes.
- v2.10: ledger drawdown + streaks — status.py now also reports max and current drawdown of the cumulative ledger P&L curve and win/loss streaks (overall and per reason/symbol), so a net built through a deep hole reads differently from the same net ground out steadily; first persistent test suite (test_ledger.py, 9 tests). Reporting only; no trading or guard behavior changes.
- v2.9: ledger expectancy summary — status.py now reports all-time ledger stats (win rate, expectancy per exit, avg win/loss, profit factor) cut by exit reason and symbol via ledger.py, with recovered and unpriced exits flagged instead of silently averaged in. Reporting only; no trading or guard behavior changes.
- v2.8: ledger-vs-broker reconciliation — status.py pairs Alpaca buy/sell fills FIFO per contract (reconcile.py) and prints today's realized fill P&L next to the ledger's estimated P&L, flagging divergence over $25 and sells it could not pair with a fetched buy. Reporting only; the daily guard still runs on estimates.
- v2.7: trade ledger — append-only trades.jsonl records every entry and exit (time, symbol, OCC, qty, reason, est P&L, running day P&L) so a day's trading can be reviewed or reconciled against broker fills; status.py prints today's entries/exits, net est P&L, and exits by reason.
- v2.6: startup position recovery — re-adopt today's open 0DTE legs from the broker at boot (ATR exits + EOD flatten cover them; entry unknown, measured from recovery price); TradierBroker.positions() added; broker outages during recovery never stop the bot.
- v2.5: live paper monitoring — state.json heartbeat, status.py, run_live.sh launcher, data-staleness warning.
- v2.4: backtest correctness fixes — regular-session bars only, VWAP/ORB reset daily, cooldown enforced between trades (the first run's -$116k was backtest bugs: extended-hours bars + cumulative VWAP + no cooldown, not the strategy).
- v2.3: one-command droplet setup script; Alpaca connection checker.
- v2.2: free Alpaca paper trading path (Tradier went paid).

## Short results
- Paper only. No live trades yet. Backtest pending historical 1-min data.
