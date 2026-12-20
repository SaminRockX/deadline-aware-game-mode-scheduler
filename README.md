# Deadline-Aware Game Mode Scheduler

**Author:** Sheikh Muhammad Sayeed Abdullah · **ID:** 2312585042

> **Why does my game stutter when Windows Update runs? And why does my download freeze when I give the game High priority?**
> This project builds a CPU scheduler that fixes both: **smooth 60 FPS, clear Discord voice, and +77% faster background updates** than giving the game static high priority.

This is not a classic FCFS / SJF / Round Robin comparison. It is a new scheduler design that solves a real problem:

Real-world problem: game stutter during updates, and frozen downloads or broken voice when the game gets High priority
Own algorithm: frame-deadline slack decides when game work becomes urgent (EDF) and when it shares fairly (CFS-style)
Real baselines: compared against a Linux CFS-style scheduler and Windows-style static high priority
Multi-objective optimization: smoothness, voice latency, and background throughput at the same time
Measured, not claimed: 20 runs per scheduler, a parameter sweep, an ablation study, and an honest trade-off

*Operating System Design (Optimization Project)*

![Python](https://img.shields.io/badge/Python-3.9+-blue) ![Topic](https://img.shields.io/badge/Topic-CPU%20Scheduling-orange) ![Sim](https://img.shields.io/badge/4--core-Simulation-green)

![Live demo in the terminal](assets/demo_cmd.gif)

---

## Video demo

[![Watch the demo](https://img.youtube.com/vi/dcZ7H7vpHfA/maxresdefault.jpg)](https://www.youtube.com/watch?v=dcZ7H7vpHfA)

*Click the image to watch the demo.*

---

## The problem every gamer knows

While you play, your CPU is also running Discord, a browser, and often a big update or antivirus scan. The OS scheduler has to share 4 cores between all of them.

| Approach | What happens |
|---|---|
| **Fair sharing** (Round Robin, Linux CFS) | Everyone gets an equal share → the game misses frames → **stutter** |
| **Static high priority** (Task Manager → "High") | The game takes everything, even work it doesn't need → **update crawls, Discord voice breaks** |

A 60 Hz monitor only shows **one new frame every 16.7 ms**. Extra frames are never seen, so the CPU spent on them is wasted.

## The idea

> **Not all game work is urgent. Only the work for the next frame is, and only when its deadline gets close.**

The scheduler has two classes:

| Class | Who | Order |
|---|---|---|
| **Urgent** | Discord audio packets (5 ms deadline) · game frame work **when slack is low** | Earliest deadline first (EDF) |
| **Fair** | Game frame work **with slack** · game asset streaming · browser · update | Linux CFS-style fair share |

```
slack = frame deadline − now − estimated time to finish the frame
slack ≥ 12 ms  →  the game shares the CPU fairly
slack < 12 ms  →  the frame becomes URGENT and runs first
```

- **Frame deadline** = the next screen refresh that needs a new frame (vsync-aligned)
- **Time to finish** is *predicted*, not known: a moving average of past frames, scaled up if the current frame's first stage is running long (a "heavy" frame)

## Results

Average of **20 runs** (20 s each, 4 cores, 60 Hz monitor, game + Discord + browser + update):

| Scheduler | Stutter % ↓ | Discord late % ↓ | Update CPU (cores) ↑ | Input-to-screen latency (ms) ↓ |
|---|---|---|---|---|
| Round Robin | 9.87 | 0.00 | **1.98** | 22.7 |
| Fair (CFS-like) | 3.00 | 0.00 | 1.81 | 19.9 |
| Static Game Priority | 0.11 | 0.52 | 1.02 | **14.4** |
| **Game Mode (ours)** | **0.10** | **0.00** | 1.80 | 22.0 |

 **97% less stutter** than fair (CFS-like) scheduling, as smooth as static high priority
 **+77% faster background update** than static high priority
 **0 late Discord voice packets** (static priority: 0.52%)

### What the player sees
![Screen timeline](results/2_screen_timeline.png)

### Where the CPU goes
![CPU share](results/3_cpu_share.png)

<details>
<summary>More figures</summary>

![Comparison](results/1_comparison.png)
![Margin tuning](results/4_margin_tuning.png)
</details>

### Ablation (what each part does)

| Variant | Stutter % | Update CPU | Latency (ms) |
|---|---|---|---|
| **Game Mode (full)** | **0.10** | **1.80** | 22.0 |
| without slack (always boost game frames) | 0.24 | 1.45 | 14.9 |
| without Discord deadline | 0.15 | 1.80 | 22.0 |
| Fair (CFS-like), neither | 3.00 | 1.81 | 19.9 |

**Slack is the key idea:** it raises update speed from 1.45 to 1.80 cores with no loss in smoothness. The Discord deadline adds little here, because fair scheduling already gives waking audio threads a head start.

## Skills demonstrated

- **Operating systems:** Round Robin, Linux CFS (vruntime, min_vruntime, sleeper bonus), static priority, EDF real-time scheduling, slack/laxity, frame pacing and vsync, priority classes
- **Systems modelling:** a 4-core tick-based simulator with a game engine frame pipeline (logic → parallel jobs → render), periodic audio, and phased background load
- **Experimental method:** 20 seeds per scheduler, separate seeds for tuning, a parameter sweep, an ablation study, and honest trade-off reporting
- **Debugging:** found and fixed a CFS wake-up starvation bug the same way Linux does (global `min_vruntime`)
- **Python:** NumPy, Matplotlib, modular code

## Project structure

| File | Purpose |
|---|---|
| `config.py` | Cores, refresh rate, game/Discord/update workload |
| `simulator.py` | 4-core simulator, game frame pipeline, screen and metrics |
| `schedulers.py` | Round Robin, Fair (CFS-like), Static priority, **Game Mode (ours)** |
| `main.py` | All experiments and figures |
| `demo.py` | 2-second live demo for presentations |
| `results/` | Figures, `comparison.csv`, `ablation.csv` |

## Run it

```bash
pip install -r requirements.txt
python main.py
```
A full run takes about 2 minutes. For a quick 2-second demo, run `python demo.py`. Fixed seeds make every run produce the same results.

## Limitations and future work

- **+7.6 ms input-to-screen latency** vs. static priority: frames are finished "just in time", so a shown frame is a little older. Competitive e-sports players may prefer static priority. Lowering the margin trades update speed for responsiveness.
- **Simulation only:** game work is modelled, not measured from a real game. Frame stages are assumed known to the OS (a real version would need a hint from the game or graphics driver).
- **Next:** implement it on real Linux with `sched_ext` (eBPF) and a frame-deadline hint from the game; support variable-refresh (G-Sync/FreeSync) displays.
