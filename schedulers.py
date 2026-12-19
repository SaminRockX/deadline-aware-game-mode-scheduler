"""
schedulers.py
-------------
The four schedulers compared in this project:

1. Round Robin           : every thread takes 2 ms turns. No favourites.
2. Fair (CFS-like)       : like Linux CFS. The thread with the least CPU time so far
                           runs first; waking threads get a small head start.
3. Static Game Priority  : like setting the game to "High" in Task Manager.
                           All game threads always run first.
4. Game Mode (ours)      : Deadline-Aware Game Mode Scheduler
"""

from collections import deque
import config as C


class Policy:
    name = "base"

    def on_wake(self, sim, th):
        pass

    def account(self, sim, th, dt):
        pass

    def pick(self, sim, runnable, n):
        raise NotImplementedError


# ----------------------------------------------------------------------
class RoundRobin(Policy):
    name = "Round Robin"

    def __init__(self):
        self.queue = deque()

    def on_wake(self, sim, th):
        th.quantum_used = 0.0
        if th not in self.queue:
            self.queue.append(th)

    def pick(self, sim, runnable, n):
        for th in runnable:                 # make sure threads with new work are in the queue
            if th not in self.queue:
                self.queue.append(th)
        return [th for th in self.queue if th.runnable()][:n]

    def account(self, sim, th, dt):
        th.quantum_used += dt
        if th.quantum_used >= C.QUANTUM or th.remaining <= 1e-9:
            self.queue.remove(th)
            th.quantum_used = 0.0
            self.queue.append(th)          # turn over -> back of the queue


# ----------------------------------------------------------------------
class FairCFS(Policy):
    """Simplified Linux CFS: lowest vruntime (CPU time received so far) runs first."""
    name = "Fair (CFS-like)"
    SLEEPER_BONUS = 3.0

    def __init__(self):
        self.min_vruntime = 0.0     # as in Linux: never moves backwards

    def on_wake(self, sim, th):
        # lowest vruntime among threads that were already runnable (not those waking together)
        live = [t.vruntime for t in sim.threads if t.was_runnable and t is not th]
        if live:
            self.min_vruntime = max(self.min_vruntime, min(live))
        th.vruntime = max(th.vruntime, self.min_vruntime - self.SLEEPER_BONUS)

    def account(self, sim, th, dt):
        th.vruntime += dt

    def fair_order(self, threads):
        return sorted(threads, key=lambda t: t.vruntime)

    def pick(self, sim, runnable, n):
        return self.fair_order(runnable)[:n]


# ----------------------------------------------------------------------
class StaticGamePriority(FairCFS):
    """All threads of the game process (streaming included) always run first."""
    name = "Static Game Priority"

    def pick(self, sim, runnable, n):
        game = [t for t in runnable if t.is_game]
        other = [t for t in runnable if not t.is_game]
        return (self.fair_order(game) + self.fair_order(other))[:n]


# ----------------------------------------------------------------------
class GameModeScheduler(FairCFS):
    """
    ===== OUR OPTIMIZATION: Deadline-Aware Game Mode =====

    Core idea: "Not all game work is urgent. Only the work for the next frame is,
               and only when its deadline is close."

    Two classes:
      URGENT - ordered by deadline (EDF: earliest deadline first)
           - Discord audio packet (5 ms deadline)
           - Game frame work, but only when the frame's slack is low
      FAIR   - everyone else shares the CPU like CFS
           - Game frame work that still has slack
           - Game streaming, browser, background update

    slack = frame deadline - now - predicted time to finish the frame
      slack high -> the game shares the CPU politely
      slack < BOOST_MARGIN (12 ms) -> the game frame becomes URGENT

    Result: a frame is ready before every screen refresh, but no CPU is wasted
    on frames the monitor cannot show. The spare CPU goes to Discord and the update.
    """
    name = "Game Mode (ours)"
    BOOST_MARGIN = 12.0     # chosen by tuning (results/4_margin_tuning.png)

    def __init__(self, use_slack=True, audio_rt=True):
        super().__init__()
        self.use_slack = use_slack
        self.audio_rt = audio_rt
        if not use_slack:
            self.name = "Game Mode - no slack (always boost)"
        if not audio_rt:
            self.name = "Game Mode - no audio deadline"

    def frame_is_urgent(self, sim):
        if not self.use_slack:
            return True
        slack = sim.frame_deadline - sim.now - sim.estimated_frame_remaining()
        return slack < self.BOOST_MARGIN

    def pick(self, sim, runnable, n):
        urgent_frame = self.frame_is_urgent(sim)
        urgent, fair = [], []
        for t in runnable:
            if self.audio_rt and t.kind == "audio":
                urgent.append((t.deadline, t))
            elif t.frame_critical and urgent_frame:
                urgent.append((sim.frame_deadline, t))
            else:
                fair.append(t)
        urgent.sort(key=lambda x: x[0])          # EDF
        return ([t for _, t in urgent] + self.fair_order(fair))[:n]


MAIN_POLICIES = [RoundRobin, FairCFS, StaticGamePriority, GameModeScheduler]
