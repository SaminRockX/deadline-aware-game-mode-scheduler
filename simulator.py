"""
simulator.py
------------
A 4-core CPU simulator for a gaming PC. One step (tick) every 0.25 ms.

What runs on the CPU at the same time:
  Game
       - main thread   : per frame: logic -> (wait for workers) -> render
       - 6 workers     : parallel physics/AI jobs
       - 2 streaming   : texture/map loading (part of the game, but not frame-critical)
       The game is "uncapped": the next frame starts as soon as one finishes.
  Discord voice       : one packet every 10 ms; voice breaks if not done within 5 ms
  Browser             : a small job every 100 ms
  Background update   : download/install/antivirus; takes all the CPU it can get

Every tick, the scheduler (policy) chooses which 4 threads run.

Monitor 60 Hz: the screen refreshes every 16.67 ms. If no new frame is ready
by then, the old picture is shown again -> visible "stutter".
"""

import math
import random
import numpy as np

import config as C


class Thread:
    def __init__(self, name, kind):
        self.name = name
        self.kind = kind            # game_main / game_worker / game_stream / audio / browser / bg
        self.remaining = 0.0        # work left in the current job (ms); 0 means sleeping
        self.done_in_job = 0.0
        self.deadline = None
        self.frame_critical = False # is this job needed for the next frame?
        self.vruntime = 0.0         # CPU time received, for the fair scheduler
        self.quantum_used = 0.0
        self.was_runnable = False
        self.cpu_time = 0.0

    @property
    def is_game(self):
        return self.kind.startswith("game")

    def runnable(self):
        return self.remaining > 1e-9


class Simulator:
    def __init__(self, policy, seed=0, duration=C.DURATION):
        self.policy = policy
        self.rng = random.Random(seed)
        self.duration = duration
        self.now = 0.0

        self.main = Thread("game-main", "game_main")
        self.workers = [Thread(f"game-worker{i}", "game_worker") for i in range(C.WORKER_JOBS)]
        self.streams = [Thread(f"game-stream{i}", "game_stream") for i in range(C.STREAMING_THREADS)]
        self.audio = Thread("discord-audio", "audio")
        self.browser = Thread("browser", "browser")
        max_bg = max(n for _, _, n in C.BACKGROUND_PHASES)
        self.bgs = [Thread(f"update{i}", "bg") for i in range(max_bg)]
        self.threads = [self.main, *self.workers, *self.streams, self.audio, self.browser, *self.bgs]

        # ---- game frame state
        self.frame_start = 0.0
        self.frame_deadline = C.FRAME_TARGET
        self.frame_times, self.frame_finish, self.frame_starts = [], [], []
        self.ema = {"logic": 2.0, "workers": 2.2, "render": 3.0}   # learned estimate of each stage's work
        self._start_frame()

        # ---- audio / browser / streaming state
        self.audio_queue = []               # release times of waiting packets
        self.audio_latency = []
        self.next_audio = 0.0
        self.next_browser = 5.0
        self.browser_release = None
        self.browser_latency = []
        self.stream_on = [False] * len(self.streams)
        self.stream_toggle = [self.rng.uniform(0, 400) for _ in self.streams]

        # ---- timeline (for graphs): CPU used by each group per 250 ms
        self.bin_ms = 250
        nbins = int(duration // self.bin_ms) + 1
        self.cpu_bins = {k: np.zeros(nbins) for k in ("game", "audio", "browser", "bg")}

    # ------------------------------------------------------------------
    # Game frame state machine
    # ------------------------------------------------------------------
    def _work(self, rng_range):
        return self.rng.uniform(*rng_range) * self.heavy

    def _start_frame(self):
        self.heavy = C.HEAVY_FRAME_MULT if self.rng.random() < C.HEAVY_FRAME_PROB else 1.0
        self.stage = "logic"
        self.frame_start = self.now
        # Deadline = the screen refresh that must show this frame (0.5 ms safety margin).
        # It is the refresh right after the one that shows the previous frame.
        T = C.FRAME_TARGET
        last = self.frame_finish[-1] if self.frame_finish else 0.0
        shown_at = math.ceil(last / T - 1e-9) * T if last > 0 else 0.0
        self.frame_deadline = shown_at + T - 0.5
        self._give(self.main, self._work(C.LOGIC_WORK), critical=True)
        self.stage_work = {"logic": self.main.remaining}

    def _give(self, th, work, critical=False, deadline=None):
        th.remaining = work
        th.done_in_job = 0.0
        th.frame_critical = critical
        th.deadline = deadline

    def _job_done(self, th):
        t = self.now
        if th is self.main and self.stage == "logic":
            self.stage = "workers"
            ws = [self._work(C.WORKER_WORK) for _ in self.workers]
            for w, x in zip(self.workers, ws):
                self._give(w, x, critical=True)
            # 6 jobs on 4 cores run in two rounds, so time ~= rounds x average job
            rounds = -(-len(ws) // C.NUM_CORES)
            self.stage_work["workers"] = max(max(ws), rounds * sum(ws) / len(ws))
            self.stage_start = self.now
            self.main.frame_critical = False
        elif th.kind == "game_worker":
            th.frame_critical = False
            if self.stage == "workers" and all(not w.runnable() for w in self.workers):
                self.stage = "render"
                self._give(self.main, self._work(C.RENDER_WORK), critical=True)
                self.stage_work["render"] = self.main.remaining
        elif th is self.main and self.stage == "render":
            self.frame_times.append(t - self.frame_start)
            self.frame_finish.append(t)
            self.frame_starts.append(self.frame_start)
            for k in self.ema:                       # update the estimate (exponential moving average)
                self.ema[k] = 0.8 * self.ema[k] + 0.2 * self.stage_work[k]
            self._start_frame()                      # uncapped: start the next frame immediately
        elif th is self.audio:
            rel = self.audio_queue.pop(0)
            self.audio_latency.append(t - rel)
            if self.audio_queue:
                self._give(self.audio, C.AUDIO_WORK, deadline=self.audio_queue[0] + C.AUDIO_DEADLINE)
        elif th is self.browser:
            self.browser_latency.append(t - self.browser_release)

    def estimated_frame_remaining(self):
        """Predicted time until this frame is finished (learned from past frames).
        The scheduler does not know the real remaining work. It knows:
          * the average of past frames (EMA)
          * how much longer than usual this frame's logic stage took (ratio)
            -> if the frame is heavy, later stages are assumed heavy too"""
        e = self.ema
        if self.stage == "logic":
            ratio = max(1.0, self.main.done_in_job / e["logic"])
            return (max(e["logic"] * ratio - self.main.done_in_job, 0.25)
                    + (e["workers"] + e["render"]) * ratio)
        ratio = max(1.0, self.stage_work["logic"] / e["logic"])
        if self.stage == "workers":
            left = sum(w.remaining > 0 for w in self.workers)
            done = sum(w.done_in_job for w in self.workers) / len(self.workers)
            rounds = -(-left // C.NUM_CORES)
            return max(e["workers"] * ratio - done, 0.25 * rounds) + e["render"] * ratio
        return max(e["render"] * ratio - self.main.done_in_job, 0.25)

    # ------------------------------------------------------------------
    def _releases(self):
        t = self.now
        # Discord audio
        if t >= self.next_audio:
            self.audio_queue.append(self.next_audio)
            if not self.audio.runnable():
                self._give(self.audio, C.AUDIO_WORK, deadline=self.audio_queue[0] + C.AUDIO_DEADLINE)
            self.next_audio += C.AUDIO_PERIOD
        # Browser
        if t >= self.next_browser:
            if not self.browser.runnable():
                self.browser_release = t
                self._give(self.browser, C.BROWSER_WORK)
            self.next_browser += C.BROWSER_PERIOD
        # Game streaming: runs for a while, then pauses
        for i, s in enumerate(self.streams):
            if t >= self.stream_toggle[i]:
                self.stream_on[i] = not self.stream_on[i]
                self.stream_toggle[i] = t + (self.rng.uniform(300, 800) if self.stream_on[i]
                                             else self.rng.uniform(200, 600))
            s.remaining = 1e9 if self.stream_on[i] else 0.0
        # Background update threads
        n = next(c for a, b, c in C.BACKGROUND_PHASES if a <= t < b) if t < C.BACKGROUND_PHASES[-1][1] else 0
        for i, b in enumerate(self.bgs):
            b.remaining = 1e9 if i < n else 0.0

    def run(self):
        steps = int(self.duration / C.TICK)
        for _ in range(steps):
            self._releases()
            runnable = [th for th in self.threads if th.runnable()]
            for th in runnable:
                if not th.was_runnable:
                    self.policy.on_wake(self, th)
            for th in self.threads:
                th.was_runnable = th.runnable()

            chosen = self.policy.pick(self, runnable, C.NUM_CORES) if runnable else []
            b = int(self.now // self.bin_ms)
            for th in chosen:
                th.remaining -= C.TICK
                th.done_in_job += C.TICK
                th.cpu_time += C.TICK
                self.policy.account(self, th, C.TICK)
                key = "game" if th.is_game else th.kind
                self.cpu_bins[key][b] += C.TICK
            self.now += C.TICK
            for th in chosen:
                if th.remaining <= 1e-9 and th.remaining > -1:
                    th.remaining = 0.0
                    self._job_done(th)
        return self.metrics()

    # ------------------------------------------------------------------
    def screen_timeline(self):
        """For each screen refresh: was there a new frame, and how old was it."""
        T = C.FRAME_TARGET
        fin = np.array(self.frame_finish)
        starts = np.array(self.frame_starts)
        vs = np.arange(T, self.duration + 1e-9, T)
        idx = np.searchsorted(fin, vs, side="right") - 1      # newest finished frame at each refresh
        new = np.concatenate([[idx[0] >= 0], np.diff(idx) > 0])
        age = np.where(idx >= 0, vs - starts[np.maximum(idx, 0)], np.nan)
        return vs, new, age

    def metrics(self):
        T = C.FRAME_TARGET
        vs, new, age = self.screen_timeline()
        # how long each new frame stayed on screen (16.7 = smooth, 33.3 = one stutter)
        shown_at = vs[new]
        intervals = np.diff(shown_at)
        lat = np.array(self.audio_latency)
        bg_cpu = sum(b.cpu_time for b in self.bgs)
        return {
            "render_fps": 1000 * len(self.frame_finish) / self.duration,
            "stutter_pct": 100 * (1 - new.mean()),
            "one_pct_low": 1000 / np.percentile(intervals, 99),
            "worst_frame": float(intervals.max()),
            "display_latency": float(np.nanmean(age[new])),
            "audio_late_pct": 100 * float(np.mean(lat > C.AUDIO_DEADLINE)),
            "audio_p99": float(np.percentile(lat, 99)),
            "browser_latency": float(np.mean(self.browser_latency)) if self.browser_latency else 0.0,
            "bg_cores": bg_cpu / self.duration,
            "game_cores": sum(t.cpu_time for t in self.threads if t.is_game) / self.duration,
        }


REFRESH = C.REFRESH_HZ
