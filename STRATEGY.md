# STRATEGY.md — BTC Ledger bot

A slow trend-following bot for ETH, SOL and RAY quoted in BTC, written in
Python 3 standard library only (`main.py`, no network, no third-party code).

## The observation that drives it

On 15-minute candles the assets are mostly noise around a slow drift: in
the practice window each asset moved only about +0.03% per candle on
average, with a per-candle standard deviation of 0.3–0.5%. A rule that
reacts to a single candle — like the kit's momentum baseline, which buys
every up candle and sells every down one — whipsaws itself to death on
the 0.3% fee: on the practice window it made 440 trades, finished at
0.788 BTC with a 21.2% worst drawdown, and scored 0.621 BTC. This bot
therefore trades rarely, only on a confirmed multi-hour trend, and lets
winners run to the end of the window.

## Signals (per asset, from its own closes only)

- **Fast EMA** of the close, span 8 candles (2 hours).
- **Slow EMA** of the close, span 96 candles (24 hours).
- **24-hour return**: close now vs close 96 candles ago.
- The bot waits for 32 candles of history before its first buy, so the
  slow average has something to stand on.

## Entry — buy 30% of total holdings

On an asset's line, when the bot holds none of that asset, it buys 30%
of total holdings when **all** of these hold:

1. fast EMA above slow EMA by more than 0.3%;
2. 24-hour return above +0.5%;
3. at least 8 steps since that asset's last sell (cooldown, so one noisy
   candle cannot flip it straight back in);
4. portfolio drawdown from its trailing 24-hour peak below 2% (see guard);
5. no buy already waiting to fill, and the estimated BTC balance covers
   the spend.

30% per asset lets all three assets be held at once (90% deployed) while
keeping every single buy inside the BTC balance, so no order is ever
rejected for insufficient funds.

## Exit — sell 100%

When the bot holds an asset it sells the whole position when **any** of
these holds:

1. fast EMA below slow EMA by more than 0.3% (trend turned);
2. 24-hour return below −0.5%;
3. the position is down more than 2.5% from its entry price (stop-loss);
4. portfolio drawdown from its trailing 24-hour peak reaches 4%
   (drawdown guard — exits every position).

Otherwise it holds and lets the position run: there is no take-profit,
because the score's final BTC is what the end-of-window sale pays, and
the rally that pays is usually the last day of the window.

## Drawdown guard

The score is final BTC × (1 − worst drawdown), so a deep drawdown costs
as much as a bad final balance. The bot mirrors the replay's ledger in
its own head — BTC balance, pending orders, quantities, latest closes —
and tracks its equity against a **trailing** 24-hour peak. A peak from
long ago must not lock the bot out forever: a drawdown already banked is
already in the score, and sitting in BTC can never recover it, so the
guard blocks new buys only while equity is actively falling off a recent
high, and releases once equity has stabilised. Past a 4% trailing
drawdown it exits everything.

## Ledger mirroring and fills

An order decided on a line fills at the open of that asset's next
candle. The bot therefore assumes a pending order filled when the
asset's next line arrives exactly 15 minutes later, at that candle's
open, with the 0.3% fee; if the next line comes later (no candle at the
next step) the order is treated as rejected and nothing changes. Buys
are sized from its own estimated equity, so it never asks for BTC it
does not have. All money is integer pBTC; floats are used only for
trend ratios, never for balances.

## Determinism and robustness

Every decision is a pure function of the lines seen so far: no
randomness, no clock, no network, no state outside the process. Two
runs on the practice window give byte-identical decision logs. The
parameters are round numbers chosen by a coarse grid search over the
practice window and checked on each half of the window separately
(flat first half: 1 trade, score 0.994; rally second half: 3 trades,
score 1.030), not fitted to single candles or outliers. A pyramid
(add-to-winners) variant was tried and removed: its add-ons bought near
the top of the rally and scored worse.

## Practice-window result (official `grade-local`, `--driver process`)

- Score **1.047214 BTC** (1,047,214,392,873 pBTC)
- Final BTC **1.066307 BTC**, worst drawdown **1.7905%**
- **5 filled trades**, 0 of 864 decisions rejected
- Momentum baseline for comparison: score 0.620892 BTC, final 0.787967
  BTC, worst drawdown 21.2032%, 440 trades

See `BUILD.md` for the full build log.
