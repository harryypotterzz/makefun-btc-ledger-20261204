# BTC Ledger bot: slow trend following on ETH, SOL and RAY quoted in BTC.
#
# Idea (written from scratch for this competition; the baselines only showed
# the line protocol): 15-minute candles are mostly noise around a slow drift,
# so a one-candle momentum rule whipsaws itself to death on the 0.3% fee.
# This bot waits for a confirmed multi-hour trend before it buys, exits when
# the trend turns, and guards the score's drawdown multiplier by cutting
# exposure when equity falls off its peak.
#
# Per asset it keeps an exponential moving average of the close over a fast
# span (2h) and a slow span (24h), plus the 24-hour return. It buys when the
# fast average is clearly above the slow one AND the 24-hour return is
# positive; it sells everything when the fast average falls clearly below
# the slow one, the 24-hour return turns clearly negative, the position
# itself has lost STOP_PCT from its entry, or portfolio drawdown passes
# DD_EXIT. After a sell it waits COOLDOWN steps before re-buying the same
# asset, so a single noisy candle cannot flip it straight back in. The
# drawdown guard reads a trailing peak (last PEAK_WIN steps): a drawdown
# already banked is already in the score, so the guard only blocks new
# buys while equity is actively falling off a recent high, and releases
# once equity has stabilised — it must never lock the bot out for the
# rest of the run.
#
# The bot mirrors the replay's ledger in its own head (BTC balance, pending
# orders, quantities, latest closes) so it never asks for BTC it does not
# have and can track its equity peak for the drawdown guard. Fills are
# assumed at the next candle's open, exactly as the rules state; an order
# whose asset shows no candle at the next step is treated as rejected.
# All money is integer pBTC; floats are used only for trend ratios, never
# for balances, and every decision is a pure function of the lines seen so
# far, so two runs give identical decisions.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line in per asset per
# 15-minute step (ETH, SOL, RAY), one JSON decision out per line, flushed
# immediately; read until EOF, then exit. A line it cannot parse is answered
# hold so the bot stays in lockstep.
#
# Tunable constants below can be overridden by environment variables of the
# same name while backtesting locally; the graded run uses the defaults.

import json
import os
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_BPS = 30
BPS = 10_000
HOLD = {"action": "hold"}


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# --- strategy parameters (defaults are the shipped, backtested values) ---
EMA_FAST = _int("EMA_FAST", 8)         # fast EMA span, in candles (8 x 15m = 2h)
EMA_SLOW = _int("EMA_SLOW", 96)        # slow EMA span, in candles (96 x 15m = 24h)
MOM_N = _int("MOM_N", 96)              # momentum lookback, in candles (96 x 15m = 24h)
WARMUP = _int("WARMUP", 32)            # candles of history before any buy
BUY_EPS = _float("BUY_EPS", 0.003)     # fast EMA must clear slow EMA by this much
BUY_MOM = _float("BUY_MOM", 0.005)     # 24h return must exceed this to buy
SELL_EPS = _float("SELL_EPS", 0.003)   # fast EMA must fall below slow EMA by this much
SELL_MOM = _float("SELL_MOM", -0.005)  # 24h return below this sells
STOP_PCT = _float("STOP_PCT", 0.025)   # per-position stop: sell if down this much from entry
BUY_PCT = _int("BUY_PCT", 30)          # percent of total holdings per buy
COOLDOWN = _int("COOLDOWN", 8)         # steps to wait after a sell before re-buying
DD_BLOCK = _float("DD_BLOCK", 0.02)    # drawdown past this blocks new buys
DD_EXIT = _float("DD_EXIT", 0.04)      # drawdown past this exits every position
PEAK_WIN = _int("PEAK_WIN", 96)        # steps of equity history the peak is read over


def after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


class Asset:
    def __init__(self):
        self.closes = []          # int closes, pBTC per unit
        self.ema_fast = None      # float
        self.ema_slow = None      # float
        self.held = False         # position believed open
        self.qty = 0              # estimated quantity, 10^-12 units
        self.entry = 0            # estimated fill price (open of fill candle)
        self.entry_step = -10 ** 9  # step the position was opened
        self.pending = None       # (side, t decided, amount) amount: spend pBTC or qty
        self.last_sell_step = -10 ** 9
        self.latest_close = 0

    def update(self, close):
        self.closes.append(close)
        self.latest_close = close
        f = float(close)
        af = 2.0 / (EMA_FAST + 1)
        as_ = 2.0 / (EMA_SLOW + 1)
        self.ema_fast = f if self.ema_fast is None else af * f + (1.0 - af) * self.ema_fast
        self.ema_slow = f if self.ema_slow is None else as_ * f + (1.0 - as_) * self.ema_slow

    def mom(self):
        """Return over the last MOM_N candles, as a fraction, or None."""
        if len(self.closes) <= MOM_N:
            return None
        return self.closes[-1] / self.closes[-1 - MOM_N] - 1.0

    def trend_up(self):
        return self.ema_fast > self.ema_slow * (1.0 + BUY_EPS)

    def trend_down(self):
        return self.ema_fast < self.ema_slow * (1.0 - SELL_EPS)


class Bot:
    def __init__(self):
        self.assets = {a: Asset() for a in ("ETH", "SOL", "RAY")}
        self.btc = START_PBTC       # estimated BTC balance, pBTC
        self.equity_hist = []       # (step, equity) for the trailing peak
        self.step = -1              # step index, counted from first line's t
        self.t0 = None

    def equity(self):
        e = self.btc
        for a in self.assets.values():
            if a.qty > 0:
                e += (a.qty * a.latest_close) // PBTC
        return e

    def drawdown(self):
        """Drawdown from the trailing peak (last PEAK_WIN steps). A peak from
        long ago must not lock the bot out forever: once a drawdown is banked
        it is already in the score, and sitting in BTC can never recover it —
        only a fresh, well-timed trade can. The guard therefore watches the
        recent peak, so it blocks buys while equity is actively falling off a
        recent high and releases once equity has stabilised."""
        e = self.equity()
        self.equity_hist.append((self.step, e))
        while self.equity_hist and self.equity_hist[0][0] <= self.step - PEAK_WIN:
            self.equity_hist.pop(0)
        peak = max(v for _, v in self.equity_hist)
        return 1.0 - e / peak

    def settle_pending(self, asset, t, open_):
        """Apply the fill of the order decided on this asset's previous line,
        if this candle is the very next step (otherwise it was rejected)."""
        a = self.assets[asset]
        p = a.pending
        a.pending = None
        if p is None:
            return
        side, t_decided, amount = p
        if t != t_decided + STEP_MS:
            return  # no candle at the next step: rejected, nothing changed
        if side == "buy":
            q = (after_fee(amount) * PBTC) // open_
            if q > 0:
                self.btc -= amount
                a.qty += q
                a.entry = open_
                a.entry_step = self.step
                a.held = True
        else:  # sell
            q = amount
            gross = (q * open_) // PBTC
            self.btc += after_fee(gross)
            a.qty -= q
            if a.qty <= 0:
                a.qty = 0
                a.held = False
                a.last_sell_step = self.step

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        if self.t0 is None:
            self.t0 = t
        self.step = (t - self.t0) // STEP_MS
        a = self.assets[asset]
        o, k = int(open_), int(close)
        self.settle_pending(asset, t, o)
        a.update(k)

        dd = self.drawdown()
        mom = a.mom()

        if a.held:
            stop_hit = a.entry > 0 and k < a.entry * (1.0 - STOP_PCT)
            if dd >= DD_EXIT or a.trend_down() or (mom is not None and mom < SELL_MOM) or stop_hit:
                a.pending = ("sell", t, a.qty)
                return {"action": "sell", "pct": 100}
            return HOLD

        # Not holding: consider a buy.
        if a.pending is not None:
            return HOLD  # a buy is already waiting to fill
        if len(a.closes) < WARMUP:
            return HOLD
        if self.step - a.last_sell_step < COOLDOWN:
            return HOLD
        if dd >= DD_BLOCK:
            return HOLD
        if not a.trend_up():
            return HOLD
        if mom is None or mom < BUY_MOM:
            return HOLD
        # Never spend BTC we do not have: the replay rejects the order anyway.
        spend = (self.equity() * BUY_PCT) // 100
        waiting_buys = sum(
            p[2] for x in self.assets.values() if x.pending is not None
            for p in [x.pending] if p[0] == "buy"
        )
        if spend > self.btc - waiting_buys:
            return HOLD
        a.pending = ("buy", t, spend)
        return {"action": "buy", "pct": BUY_PCT}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
