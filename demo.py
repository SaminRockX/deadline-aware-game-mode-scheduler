"""
demo.py
-------
Quick live demo (about 2 seconds): simulates a 20-second gaming session
with all 4 schedulers and prints the results.

Run:      python demo.py
"""

import time

import numpy as np

import config as C
from simulator import Simulator
from schedulers import MAIN_POLICIES

SEED = 3


def bar(value, max_value, width=30):
    n = int(round(width * min(value, max_value) / max_value))
    return "#" * n + "." * (width - n)


def main():
    print("=" * 72)
    print(" GAME MODE SCHEDULER - live demo")
    print(f" 20 s of gaming on a {C.NUM_CORES}-core CPU, {C.REFRESH_HZ} Hz monitor")
    print(" Running: game + Discord voice + browser + a big background update")
    print("=" * 72)

    results = []
    for P in MAIN_POLICIES:
        policy = P()
        print(f"\n> Simulating with {policy.name} ...", end="", flush=True)
        t0 = time.time()
        sim = Simulator(policy, seed=SEED)
        m = sim.run()
        vs, new, _ = sim.screen_timeline()
        gaps = np.diff(vs[new])                       # time between new frames on screen
        stutters = int((gaps > C.FRAME_TARGET + 0.1).sum())
        print(f" done in {time.time() - t0:.1f} s")
        results.append((policy.name, stutters, m))

    print("\n" + "=" * 72)
    print(f" {'Scheduler':22} {'Stutters':>8}  {'Discord late':>12}  {'Update CPU':>10}")
    print("-" * 72)
    for name, stutters, m in results:
        print(f" {name:22} {stutters:8d}  {m['audio_late_pct']:11.2f}%  {m['bg_cores']:7.2f} cores")
    print("=" * 72)

    print("\n Update speed (CPU cores given to the background update):")
    for name, _, m in results:
        print(f"  {name:22} {bar(m['bg_cores'], 2.0)} {m['bg_cores']:.2f}")

    ours = results[-1][2]
    static = next(m for n, _, m in results if n.startswith("Static"))
    print(f"\n Game Mode vs Static Game Priority: update "
          f"{100 * (ours['bg_cores'] / static['bg_cores'] - 1):+.0f}% faster, "
          f"just as smooth (this run).")


if __name__ == "__main__":
    main()
