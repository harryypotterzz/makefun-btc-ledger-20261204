#!/usr/bin/env python3
"""Exact replay simulator for the BTC Ledger competition (btc-ledger/v1).

Ports sim/btc-ledger/ledger.ts (from the kit harness source) to Python with
exact integer math, and drives a bot subprocess over the lockstep line
protocol exactly as the grader does: one JSON candle line in, one decision
line out, fills at the next candle's open with a 0.3% fee.

Usage:
    python3 sim.py <bot-dir> [--params KEY=VAL ...] [--show-log]
Bot is run as: python3 -P -s <bot-dir>/main.py  (or main.ts via node if no main.py)
Params are passed to the bot process as environment variables.
"""
import gzip
import json
import os
import subprocess
import sys

KIT = os.path.expanduser(
    "~/workspace/makefun/kits/btc-ledger-20261204/"
    "u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit"
)
DATA = os.path.join(KIT, "dataset", "candles")
UNIVERSE = ["ETH", "SOL", "RAY"]
PBTC = 10 ** 12
START = PBTC
FEE_BPS = 30
BPS = 10_000
STEP_MS = 15 * 60_000


def load_series(name):
    out = {}
    with gzip.open(os.path.join(DATA, name + ".ndjson.gz"), "rt") as f:
        for line in f:
            c = json.loads(line)
            out[c["t"]] = {k: int(v) for k, v in c.items() if k in "ohlc"}
            out[c["t"]]["t"] = c["t"]
    return out


def build_steps():
    btc = load_series("BTC")
    assets = {a: load_series(a) for a in UNIVERSE}
    steps = []
    for t in sorted(btc):
        step = []
        for a in UNIVERSE:
            if t not in assets[a]:
                continue
            ac, bc = assets[a][t], btc[t]
            o = (ac["o"] * PBTC) // bc["o"]
            c = (ac["c"] * PBTC) // bc["c"]
            h = max(o, c, (ac["h"] * PBTC) // bc["l"])
            l = min(o, c, (ac["l"] * PBTC) // bc["h"])
            step.append({"asset": a, "t": t, "o": o, "h": h, "l": l, "c": c})
        steps.append(step)
    return steps


def value(q, p):
    return (q * p) // PBTC


def after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


def parse_decision(line):
    try:
        x = json.loads(line)
    except Exception:
        return None
    if not isinstance(x, dict):
        return None
    keys = sorted(x.keys())
    if x.get("action") == "hold":
        return ("hold",) if keys == ["action"] else None
    if x.get("action") not in ("buy", "sell"):
        return None
    if keys != ["action", "pct"]:
        return None
    pct = x["pct"]
    if not isinstance(pct, (int, float)) or isinstance(pct, bool):
        return None
    if pct != int(pct) or not (20 <= pct <= 100):
        return None
    return (x["action"], int(pct))


class Engine:
    def __init__(self, steps):
        self.steps = steps
        self.btc = START
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.curve = [START]
        self.trades = 0
        self.pending = []  # (asset, side, amount, step)
        self.log = []

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += value(q, self.latest[a])
        return e

    def run(self, decide):
        last = len(self.steps) - 1
        for k, step in enumerate(self.steps):
            self._fill(k, step)
            for cd in step:
                self.latest[cd["asset"]] = cd["c"]
                self._decide_one(k, cd, decide(k, cd), k == last)
            self.curve.append(self.equity())
        for p in self.pending:
            self.log.append((last, p[0], "rejected", "after_end"))
        self.pending = []
        for a in UNIVERSE:
            q = self.qty[a]
            if q == 0:
                continue
            gross = value(q, self.latest[a])
            b = after_fee(gross)
            self.btc += b
            self.qty[a] = 0
            self.log.append((last, a, "close", self.latest[a], q, b, gross - b))
        self.curve.append(self.btc)

    def _decide_one(self, k, cd, line, is_last):
        d = parse_decision(line)
        if d is None:
            self.log.append((k, cd["asset"], "rejected", "malformed"))
            return
        if d[0] == "hold":
            self.log.append((k, cd["asset"], "hold"))
            return
        if is_last:
            self.log.append((k, cd["asset"], "rejected", "after_end"))
            return
        want = (self.equity() * d[1]) // 100
        if d[0] == "buy":
            waiting = sum(p[2] for p in self.pending if p[1] == "buy")
            if want > self.btc - waiting:
                self.log.append((k, cd["asset"], "rejected", "insufficient_btc"))
                return
            self.pending.append((cd["asset"], "buy", want, k))
            return
        selling = sum(p[2] for p in self.pending if p[1] == "sell" and p[0] == cd["asset"])
        left = self.qty[cd["asset"]] - selling
        if left <= 0:
            self.log.append((k, cd["asset"], "rejected", "no_position"))
            return
        q = (want * PBTC) // cd["c"]
        if q == 0:
            self.log.append((k, cd["asset"], "rejected", "zero_qty"))
            return
        self.pending.append((cd["asset"], "sell", min(q, left), k))

    def _fill(self, k, step):
        opens = {cd["asset"]: cd["o"] for cd in step}
        for p in self.pending:
            asset, side, amount, decided = p
            if asset not in opens:
                self.log.append((k, asset, "rejected", "no_candle"))
                continue
            open_ = opens[asset]
            if side == "buy":
                q = (after_fee(amount) * PBTC) // open_
                if q == 0:
                    self.log.append((k, asset, "rejected", "zero_qty"))
                    continue
                self.btc -= amount
                self.qty[asset] += q
                self.log.append((k, asset, "fill", "buy", open_, q, amount, amount - after_fee(amount), decided))
            else:
                gross = value(amount, open_)
                b = after_fee(gross)
                self.btc += b
                self.qty[asset] -= amount
                self.log.append((k, asset, "fill", "sell", open_, amount, b, gross - b, decided))
            self.trades += 1
        self.pending = []


def score_of(curve, trades):
    peak = curve[0]
    num, den = 1, 1
    for e in curve:
        if e > peak:
            peak = e
        if e * den < num * peak:
            num, den = e, peak
    final = curve[-1]
    return {
        "final": final,
        "keep_num": num,
        "keep_den": den,
        "score": (final * num) // den,
        "drawdown_ppm": ((den - num) * 1_000_000) // den,
        "trades": trades,
    }


def run_bot(bot_dir, steps, env_extra=None):
    main_py = os.path.join(bot_dir, "main.py")
    main_ts = os.path.join(bot_dir, "main.ts")
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    if os.path.exists(main_py):
        cmd = ["python3", "-P", "-s", main_py]
    elif os.path.exists(main_ts):
        cmd = ["node", main_ts]
    else:
        raise SystemExit("no main.py or main.ts in " + bot_dir)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env, bufsize=1)
    answers = []

    def decide(k, cd):
        line = json.dumps({"asset": cd["asset"], "t": cd["t"],
                           "open": str(cd["o"]), "high": str(cd["h"]),
                           "low": str(cd["l"]), "close": str(cd["c"]),
                           "volume": "0"}, separators=(",", ":"))
        proc.stdin.write(line + "\n")
        proc.stdin.flush()
        ans = proc.stdout.readline()
        if not ans:
            raise SystemExit("bot exited early at step %d (%s)" % (k, cd["asset"]))
        answers.append(ans.rstrip("\n"))
        return ans

    eng = Engine(steps)
    eng.run(decide)
    proc.stdin.close()
    try:
        rc = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = "timeout"
    err = proc.stderr.read()
    return eng, score_of(eng.curve, eng.trades), answers, rc, err


def fmt_pbtc(x):
    return "%.6f BTC" % (x / PBTC)


def main():
    bot_dir = sys.argv[1]
    env_extra = {}
    show_log = False
    for a in sys.argv[2:]:
        if a == "--show-log":
            show_log = True
        elif "=" in a:
            k, v = a.split("=", 1)
            env_extra[k] = v
    steps = build_steps()
    eng, sc, answers, rc, err = run_bot(bot_dir, steps, env_extra)
    print("bot: %s  exit=%s  stderr_bytes=%d" % (bot_dir, rc, len(err.encode())))
    if err.strip():
        print("stderr (first 500 chars):", err[:500].replace("\n", " | "))
    print("final:      %s (%d pBTC)" % (fmt_pbtc(sc["final"]), sc["final"]))
    print("drawdown:   %d ppm (%.4f%%)" % (sc["drawdown_ppm"], sc["drawdown_ppm"] / 1e4))
    print("score:      %s (%d pBTC)" % (fmt_pbtc(sc["score"]), sc["score"]))
    print("trades:     %d filled" % sc["trades"])
    fills = [e for e in eng.log if e[2] == "fill"]
    rej = [e for e in eng.log if e[2] == "rejected"]
    print("fills: %d  rejects: %d %s" % (len(fills), len(rej),
          {r: sum(1 for e in rej if e[3] == r) for r in set(e[3] for e in rej)} if rej else ""))
    if show_log:
        for e in eng.log:
            if e[2] != "hold":
                print(e)
    return sc


if __name__ == "__main__":
    main()
