[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/harryypotterzz/makefun-btc-ledger-20261204/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/harryypotterzz/makefun-btc-ledger-20261204/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger — slow trend bot for ETH, SOL and RAY vs BTC

A trading bot for the make.fun bounty **"BTC Ledger: Trade 14 Assets,
Keep the Most BTC"** ($50, 3 paid places). It starts with 1 BTC of paper
money and trades ETH, SOL and RAY against BTC on 15-minute candles,
scored on final BTC × (1 − worst drawdown).

The bot is a slow trend follower: it buys 30% of holdings only when an
asset's 2-hour EMA is clearly above its 24-hour EMA **and** its 24-hour
return is positive, and sells everything when the trend turns, the
24-hour return goes clearly negative, the position hits a 2.5% stop, or
portfolio drawdown from its trailing peak reaches 4%. It trades rarely
on purpose — single-candle momentum whipsaws itself to death on the
0.3% fee. See [STRATEGY.md](STRATEGY.md) for the full rules.

## Practice-window result

Official `grade-local` on the 1–4 Dec practice window: **score
1.047214 BTC** (final 1.066307 BTC, worst drawdown 1.7905%, 5 trades) —
vs 0.620892 BTC for the kit's momentum baseline. Full log:
[BUILD.md](BUILD.md).

## Run it

```sh
python3 main.py
```

Python 3 standard library only — no network, no third-party packages.
It reads one JSON candle line per 15-minute step on stdin
(`agent-fun/btc-ledger/v1`) and answers exactly one JSON decision per
line on stdout, flushed immediately, until EOF. Deterministic: two runs
give byte-identical decisions.
