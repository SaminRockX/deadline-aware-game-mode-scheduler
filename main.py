"""
main.py
-------
Runs all experiments:
  Step 1: 4 schedulers x 20 random runs (seeds) -> average results
  Step 2: Screen timeline - when each scheduler stutters (one run)
  Step 3: Who gets the CPU (Static vs ours)
  Step 4: BOOST_MARGIN tuning (why 12 ms)
  Step 5: Ablation - what each part of our scheduler contributes

Run:      python main.py        (about 2 minutes)
Output:   the results/ folder
"""

import csv
import os
import statistics as st

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config as C
from simulator import Simulator
from schedulers import (RoundRobin, FairCFS, StaticGamePriority, GameModeScheduler,
                        MAIN_POLICIES)

OUT = "results"
os.makedirs(OUT, exist_ok=True)
SEEDS = range(20)
KEYS = ["stutter_pct", "one_pct_low", "audio_late_pct", "audio_p99", "bg_cores",
        "display_latency", "render_fps", "browser_latency", "game_cores"]
COLORS = {"Round Robin": "#b0b0b0", "Fair (CFS-like)": "#7f7f7f",
          "Static Game Priority": "#e0a040", "Game Mode (ours)": "#2e7dd1"}


def evaluate(make_policy, seeds=SEEDS):
    runs = [Simulator(make_policy(), seed=s).run() for s in seeds]
    return {k: st.mean(r[k] for r in runs) for k in KEYS}


def shade_phases(ax):
    for a, b, n in C.BACKGROUND_PHASES:
        if n >= 6:
            ax.axvspan(a / 1000, b / 1000, color="#f2dede", alpha=0.5, lw=0)


# ======================================================================
def step1_compare():
    print("=" * 78)
    print(f"STEP 1: 4 schedulers x {len(SEEDS)} runs (20 s each, 4 cores, 60 Hz monitor)")
    print("=" * 78)
    res = {P().name: evaluate(P) for P in MAIN_POLICIES}

    print(f"{'Scheduler':22}{'Stutter%':>9}{'1%Low':>7}{'Discord late%':>14}"
          f"{'Update CPU':>11}{'Latency':>9}{'RenderFPS':>10}")
    for n, m in res.items():
        print(f"{n:22}{m['stutter_pct']:9.2f}{m['one_pct_low']:7.1f}{m['audio_late_pct']:14.2f}"
              f"{m['bg_cores']:11.2f}{m['display_latency']:9.1f}{m['render_fps']:10.1f}")

    with open(f"{OUT}/comparison.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scheduler"] + KEYS)
        for n, m in res.items():
            w.writerow([n] + [round(m[k], 3) for k in KEYS])

    ours, static, cfs = res["Game Mode (ours)"], res["Static Game Priority"], res["Fair (CFS-like)"]
    print("\nGame Mode (ours) vs Static Game Priority:")
    print(f"  Background update speed : {100 * (ours['bg_cores'] / static['bg_cores'] - 1):+.0f}%")
    print(f"  Stutter                 : {static['stutter_pct']:.2f}% -> {ours['stutter_pct']:.2f}%")
    print(f"  Discord late packets    : {static['audio_late_pct']:.2f}% -> {ours['audio_late_pct']:.2f}%")
    print(f"  Input-to-screen latency : {static['display_latency']:.1f} -> {ours['display_latency']:.1f} ms")
    print("Game Mode (ours) vs Fair (CFS-like):")
    print(f"  Stutter                 : {cfs['stutter_pct']:.2f}% -> {ours['stutter_pct']:.2f}% "
          f"({100 * (1 - ours['stutter_pct'] / cfs['stutter_pct']):.0f}% fewer)")
    print(f"  Background update speed : {100 * (ours['bg_cores'] / cfs['bg_cores'] - 1):+.1f}%")

    # ---- 4-panel bar chart
    names = list(res)
    panels = [("stutter_pct", "Screen stutter (%)\nlower = smoother", "%.2f"),
              ("audio_late_pct", "Discord voice packets late (%)\nlower = clearer voice", "%.2f"),
              ("bg_cores", "Update/download CPU (cores)\nhigher = faster update", "%.2f"),
              ("display_latency", "Input-to-screen latency (ms)\nlower = more responsive", "%.1f")]
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.6))
    for ax, (k, t, fmt) in zip(axes, panels):
        vals = [res[n][k] for n in names]
        bars = ax.bar(range(len(names)), vals, color=[COLORS[n] for n in names])
        ax.bar_label(bars, fmt=fmt, fontsize=9)
        ax.set_xticks(range(len(names)))
        ax.set_xticklabels([n.replace(" (", "\n(").replace("Static Game", "Static\nGame") for n in names], fontsize=8)
        ax.set_title(t, fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle(f"Average of {len(SEEDS)} runs — only Game Mode is good on all of the first three", fontsize=12)
    fig.tight_layout(); fig.savefig(f"{OUT}/1_comparison.png", dpi=150); plt.close(fig)
    return res


# ======================================================================
def step2_screen_timeline(seed=3):
    print("\n" + "=" * 78)
    print("STEP 2: Screen timeline (what the player sees), one run")
    print("=" * 78)
    fig, axes = plt.subplots(4, 1, figsize=(12, 8), sharex=True)
    for ax, P in zip(axes, MAIN_POLICIES):
        sim = Simulator(P(), seed=seed)
        m = sim.run()
        vs, new, _ = sim.screen_timeline()
        shown = vs[new]
        iv = np.diff(shown)
        shade_phases(ax)
        ax.plot(shown[1:] / 1000, iv, color=COLORS[sim.policy.name], lw=1)
        bad = iv > C.FRAME_TARGET + 0.1
        ax.scatter(shown[1:][bad] / 1000, iv[bad], color="#c0392b", s=14, zorder=3)
        ax.axhline(C.FRAME_TARGET, color="#2e9e5b", ls="--", lw=0.8)
        ax.set_ylim(10, 55)
        ax.set_ylabel("ms", fontsize=8)
        ax.set_title(f"{sim.policy.name}: {int(bad.sum())} stutters, "
                     f"Discord late {m['audio_late_pct']:.1f}%, update CPU {m['bg_cores']:.2f} cores",
                     fontsize=10, loc="left")
        print(f"  {sim.policy.name:22}: {int(bad.sum())} stutters")
    axes[-1].set_xlabel("Time (s)   — red band = heavy background update, red dots = stutter")
    fig.suptitle("Time between new frames on a 60 Hz screen (flat 16.7 ms line = perfectly smooth)")
    fig.tight_layout(); fig.savefig(f"{OUT}/2_screen_timeline.png", dpi=150); plt.close(fig)


# ======================================================================
def step3_cpu_share(seed=3):
    print("\n" + "=" * 78)
    print("STEP 3: Who gets the CPU over time")
    print("=" * 78)
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.3), sharey=True)
    for ax, P in zip(axes, [StaticGamePriority, GameModeScheduler]):
        sim = Simulator(P(), seed=seed)
        sim.run()
        t = np.arange(len(sim.cpu_bins["game"])) * sim.bin_ms / 1000
        scale = sim.bin_ms
        ys = [sim.cpu_bins[k] / scale for k in ("game", "audio", "browser", "bg")]
        ax.stackplot(t, *ys, labels=["Game", "Discord", "Browser", "Update / download"],
                     colors=["#2e7dd1", "#2e9e5b", "#9467bd", "#e0a040"], alpha=0.85)
        ax.set(title=sim.policy.name, xlabel="Time (s)", xlim=(0, C.DURATION / 1000), ylim=(0, 4))
        print(f"  {sim.policy.name:22}: game {sim.metrics()['game_cores']:.2f} cores, "
              f"update {sim.metrics()['bg_cores']:.2f} cores")
    axes[0].set_ylabel("CPU cores used (of 4)")
    axes[1].legend(loc="lower right", fontsize=8)
    fig.suptitle("Game Mode gives the game what it needs for 60 FPS, and the rest goes to the update")
    fig.tight_layout(); fig.savefig(f"{OUT}/3_cpu_share.png", dpi=150); plt.close(fig)


# ======================================================================
def step4_margin_tuning():
    print("\n" + "=" * 78)
    print("STEP 4: BOOST_MARGIN tuning (10 runs each)")
    print("=" * 78)
    margins = [2, 4, 6, 8, 10, 12, 14, 16]
    seeds = range(100, 110)          # separate seeds for tuning
    stut, bg = [], []
    default = GameModeScheduler.BOOST_MARGIN
    for mg in margins:
        GameModeScheduler.BOOST_MARGIN = mg
        m = evaluate(GameModeScheduler, seeds)
        stut.append(m["stutter_pct"]); bg.append(m["bg_cores"])
        print(f"  margin {mg:2d} ms: stutter {m['stutter_pct']:.2f}%  update CPU {m['bg_cores']:.2f}")
    GameModeScheduler.BOOST_MARGIN = default

    fig, a1 = plt.subplots(figsize=(8, 4.3))
    a1.plot(margins, stut, marker="o", color="#c0392b", label="Stutter %")
    a1.set(xlabel="BOOST_MARGIN (ms)", ylabel="Stutter (%)",
           title="Boosting the game earlier removes stutter; update speed barely drops")
    a2 = a1.twinx()
    a2.plot(margins, bg, marker="s", color="#e0a040", label="Update CPU (cores)")
    a2.set_ylabel("Update CPU (cores)"); a2.set_ylim(0, max(bg) * 1.2)
    a1.axvline(default, color="#2e7dd1", ls="--", lw=1)
    a1.text(default + 0.2, max(stut) * 0.9, "chosen: 12 ms", color="#2e7dd1", fontsize=9)
    a1.grid(alpha=.3)
    fig.legend(loc="upper right", bbox_to_anchor=(0.88, 0.85), fontsize=8)
    fig.tight_layout(); fig.savefig(f"{OUT}/4_margin_tuning.png", dpi=150); plt.close(fig)


# ======================================================================
def step5_ablation():
    print("\n" + "=" * 78)
    print("STEP 5: Ablation - which part of Game Mode does what")
    print("=" * 78)
    variants = [("Game Mode (full)", lambda: GameModeScheduler()),
                ("- without slack (always boost game)", lambda: GameModeScheduler(use_slack=False)),
                ("- without Discord deadline", lambda: GameModeScheduler(audio_rt=False)),
                ("Fair (CFS-like) = neither", FairCFS)]
    rows = []
    for name, mk in variants:
        m = evaluate(mk)
        rows.append((name, m))
        print(f"  {name:38}: stutter {m['stutter_pct']:.2f}%  Discord late {m['audio_late_pct']:.2f}%"
              f"  update CPU {m['bg_cores']:.2f}  latency {m['display_latency']:.1f} ms")
    with open(f"{OUT}/ablation.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["variant", "stutter_pct", "audio_late_pct", "bg_cores", "display_latency"])
        for name, m in rows:
            w.writerow([name] + [round(m[k], 3) for k in
                                 ("stutter_pct", "audio_late_pct", "bg_cores", "display_latency")])


if __name__ == "__main__":
    step1_compare()
    step2_screen_timeline()
    step3_cpu_share()
    step4_margin_tuning()
    step5_ablation()
    print(f"\nAll figures and CSV files saved in '{OUT}/'.")
