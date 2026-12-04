#!/usr/bin/env python3
"""Coarse grid search over the bot's env-tunable parameters on the practice
window, using sim.py's exact replay. Prints the top parameter sets by score.
Run: python3 tune.py [N]  (N = max combos to try, default 400)
"""
import itertools
import random
import sys

sys.path.insert(0, ".")
import sim

STEPS = sim.build_steps()


def run(params):
    env = {k: str(v) for k, v in params.items()}
    try:
        eng, sc, answers, rc, err = sim.run_bot(".", STEPS, env)
    except SystemExit as e:
        return None
    if rc != 0:
        return None
    return sc


GRID = {
    "EMA_FAST": [16, 32],
    "EMA_SLOW": [64, 96, 128],
    "MOM_N": [24, 48, 96],
    "BUY_MOM": [0.002, 0.008, 0.015],
    "SELL_MOM": [-0.005, -0.015, -0.03],
    "BUY_EPS": [0.0015, 0.003],
    "SELL_EPS": [0.0015, 0.003],
    "STOP_PCT": [0.025, 0.05, 0.10],
    "BUY_PCT": [30, 50],
    "COOLDOWN": [8, 16],
    "DD_BLOCK": [0.02, 0.04],
    "DD_EXIT": [0.04, 0.08],
    "WARMUP": [32, 96],
    "PEAK_WIN": [96],
}

if __name__ == "__main__":
    keys = list(GRID)
    combos = list(itertools.product(*[GRID[k] for k in keys]))
    random.seed(7)
    random.shuffle(combos)
    max_n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    combos = combos[:max_n]
    print("trying %d combos" % len(combos))
    results = []
    for i, vals in enumerate(combos):
        params = dict(zip(keys, vals))
        sc = run(params)
        if sc is None:
            continue
        results.append((sc["score"], sc["final"], sc["drawdown_ppm"], sc["trades"], params))
        if (i + 1) % 50 == 0:
            print("... %d done, best so far %.6f" % (i + 1, max(r[0] for r in results) / 1e12))
    results.sort(key=lambda r: -r[0])
    for score, final, dd, trades, params in results[:15]:
        print("score %.6f final %.6f dd %d ppm trades %d  %s" % (
            score / 1e12, final / 1e12, dd, trades,
            " ".join("%s=%s" % (k, v) for k, v in sorted(params.items()))))
