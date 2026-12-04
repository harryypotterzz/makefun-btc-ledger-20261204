# BUILD.md — BTC Ledger entry, build log

Entry: "BTC Ledger: Trade 14 Assets, Keep the Most BTC" ($50, places
$30/$14/$6, no entry fee), slug
`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`, harness
`btc-ledger/v1`. Deadline 2026-12-11 12:00 UTC. Built 2026-12-04.

## Strategy (summary)

Slow trend following on ETH, SOL, RAY quoted in BTC. Per asset: fast
EMA span 8 candles (2h), slow EMA span 96 (24h), 24h return. Buy 30%
of total holdings when fast EMA clears slow EMA by >0.3% AND 24h
return >+0.5%, after a 32-candle warmup and an 8-step post-sell
cooldown, blocked while trailing-peak drawdown ≥2%. Sell 100% when fast
EMA falls >0.3% below slow EMA, 24h return <−0.5%, position −2.5%
from entry (stop), or trailing-peak drawdown ≥4% (guard exits all).
No take-profit. Bot mirrors the replay ledger (BTC balance, pending
orders, quantities, latest closes) so it never overspends; fills
assumed at the next candle's open with the 0.3% fee. Integer pBTC for
all money; floats only for trend ratios. Full rules: STRATEGY.md.

## Practice-window result (1–4 Dec 2026, 288 steps, 864 lines)

Official kit grader, run 2026-12-04:

```
node cli/makefun.mjs grade-local --kit <kit> --bot <this dir> --driver process
kit verified 17 files; dataset btc-ledger-01-dev, 288 steps, 864 candle lines
status    finished
score     1047214392873 pBTC  (1.047214 BTC)
final BTC 1066306839523 pBTC  (1.066307 BTC)
worst drawdown 17905 millionths (1.7905%)
trading   5 trades (ETH 1, SOL 1, RAY 3), 0 of 864 decisions rejected
fees      7435682727 pBTC
bar       met (trades ok)
L1 regrade reproduced byte for byte
action_log_sha256 9c51c9b29a490499445b27c5d7102359f3f65d099f3d35ac74cdc2ecb0b193b5
result_sha256     e1fae0ea1348302f17a4e9a14a68ec76c76311f05e8afe3061689cf3509d0def
```

Note: `result_sha256` cannot equal the server's — the local grader ran
on Node v24.22.1 while the server uses v26.13.1, and the process driver
records no image digest. The score itself is unaffected.

### Trades (from the replay log)

| Step | Asset | Side | Spend / proceeds (pBTC) | Outcome |
|-----:|-------|------|------------------------:|---------|
| 118 | RAY | buy | 300,000,000,000 | sold step 172 for 298,951,956,948 (−0.35%) |
| 158 | ETH | buy | 301,444,961,876 | held to end, closed 327,053,489,108 (+8.5%) |
| 172 | RAY | sell | 298,951,956,948 | exit of the step-118 position |
| 231 | RAY | buy | 301,084,112,801 | held to end, closed 324,690,541,636 (+7.8%) |
| 234 | SOL | buy | 301,686,441,383 | held to end, closed 319,826,367,891 (+6.0%) |

## Momentum-baseline comparison

Kit baseline `baselines/momentum-python` (buys 20% on every up candle,
sells 100% on every down candle), same practice window, same replay
rules — run through the local exact simulator `sim.py` (validated: it
reproduces the official grade-local numbers for this bot to the pBTC):

| Bot | Score (pBTC) | Final BTC | Worst drawdown | Trades |
|-----|-------------:|----------:|---------------:|-------:|
| **This bot** | **1,047,214,392,873** | **1.066307** | **1.7905%** | **5** |
| momentum-python | 620,892,344,722 | 0.787967 | 21.2032% | 440 |
| hold (no trades) | 1,000,000,000,000 | 1.000000 | 0% | 0 |

This bot beats momentum by **+68.7% on score** (+0.426 BTC). Hold scores
1.000000 but makes no trade, so it takes no prize; this bot beats hold
too, while clearing the ≥1-trade bar.

## Determinism check

Two full runs of the bot on the practice window through `sim.py`,
decision log hashed:

- Run 1: sha256 `62e0aa5280250d6408b4d2535eee7e13c001946aa95c58188db3283f598fd2c8`
- Run 2: sha256 `62e0aa5280250d6408b4d2535eee7e13c001946aa95c58188db3283f598fd2c8`
- **Identical: yes** — 864 lines, 5 non-hold decisions, same score.

The official grader's two executions also agreed ("L1 regrade
reproduced byte for byte"). Exit code 0, 0 bytes of stderr.

## Robustness checks (same parameters, sub-windows)

| Window | Score | Final | Drawdown | Trades |
|--------|------:|------:|---------:|-------:|
| First half, steps 0–143 (flat/choppy) | 0.994437 | 1.000947 | 0.65% | 1 |
| Second half, steps 144–287 (rally) | 1.030438 | 1.049122 | 1.78% | 3 |

The bot loses almost nothing in the flat regime (one small losing
trade, −0.6% score) and captures the rally in the second half. The
runner-up parameter set (EMA fast 16 / slow 128) scored 1.044400 full
window, 0.992558 first half, 1.030438 second half — the shipped set
(fast 8 / slow 96) is at least as good in every regime.

## Tuning history

- v1 (EMA 16/64, MOM_N 24, BUY_MOM 0.002, SELL_MOM −0.005, hard
  all-time-peak drawdown block at 1.5%): score 0.961265. Two bugs:
  the 6h momentum thresholds were inside the noise band, and the
  all-time-peak block locked the bot out for the rest of the run after
  an early loss (BTC holdings can never recover a banked drawdown).
- Fix: trailing 24h peak for the drawdown guard; longer spans and
  momentum lookback. Coarse grid search (~400 + ~648 combos) over
  EMA spans, momentum lookback/thresholds, stop, sizing, cooldown,
  drawdown levels. Best cluster: EMA_FAST 8, EMA_SLOW 96–128,
  MOM_N 48–96, BUY_MOM 0.002–0.005, BUY_PCT 30, SELL_MOM −0.005.
- Pyramid variant (add 20% to a winning position after 12–48 steps):
  tried, scored worse in every variant (1.032–1.041 vs 1.044) — the
  add-ons bought near the top of the rally. Removed from `main.py`.
- Shipped parameters are the grid winner, chosen also for being the
  best or tied-best on each half-window, not just the full window.

## Verification tooling

- `sim.py` — exact replay simulator: ports the kit's
  `sim/btc-ledger/ledger.ts` to Python with exact integer math
  (BTC-quoted candles, fills at next open, 0.3% fee, equity curve,
  worst drawdown, score floored once) and drives the bot as a
  subprocess over the lockstep line protocol. Validated against the
  official `grade-local`: identical score, final, drawdown and trade
  count to the pBTC.
- `tune.py` — coarse grid search driver over the bot's env-tunable
  parameters (used for tuning only; the graded run uses the defaults
  baked into `main.py`).

## Environment notes

- Docker is not available on this VM, so `--driver docker` could not
  run; `--driver process` was used instead. It requires a `python3.13`
  binary, which Ubuntu 24.04 does not ship — a local-only shim
  (`/tmp/py313shim/python3.13` → system Python 3.12.3) was put on PATH
  for the grade-local run. The entry uses nothing Python-3.13-specific
  (stdlib `json`/`os`/`sys` only), and the server grades with its own
  pinned Python 3.13.17, so the shim affects nothing in the entry.
- Repo not yet created; no bundle/submit done by this build (parent
  handles repo creation, push, bundle and submit after go-ahead).
