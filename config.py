"""
config.py
---------
All simulation constants in one place. Time unit: milliseconds (ms).
"""

NUM_CORES = 4            # 4-core CPU (a typical gaming laptop)
TICK = 0.25              # the simulator advances 0.25 ms per step
DURATION = 20_000        # each run lasts 20 seconds

REFRESH_HZ = 60          # monitor refresh rate
FRAME_TARGET = 1000 / REFRESH_HZ   # 16.67 ms: one new frame is needed per refresh

# ---- Game frame work (one frame = logic -> parallel jobs -> render) ----
LOGIC_WORK = (1.5, 2.5)      # main thread: input, game logic
WORKER_JOBS = 6              # physics/AI/animation jobs run in parallel on 6 worker threads
WORKER_WORK = (1.5, 2.5)
RENDER_WORK = (2.5, 3.5)     # main thread: building draw calls
HEAVY_FRAME_PROB = 0.05      # 5% of frames are "heavy" (explosions, new areas)
HEAVY_FRAME_MULT = 1.8

# ---- Game asset streaming threads (texture/map loading) ----
STREAMING_THREADS = 2        # switch on and off; use all the CPU they get while on

# ---- Discord voice ----
AUDIO_PERIOD = 10.0          # one audio packet every 10 ms
AUDIO_WORK = 0.5
AUDIO_DEADLINE = 5.0         # voice breaks if a packet is not processed within 5 ms

# ---- Browser (a guide or video open) ----
BROWSER_PERIOD = 100.0
BROWSER_WORK = 4.0

# ---- Background: game update / Windows Update / antivirus ----
# (start ms, end ms, number of CPU-hungry threads)
BACKGROUND_PHASES = [
    (0, 4_000, 1),        # download only
    (4_000, 12_000, 6),   # download + decompress + install (many threads)
    (12_000, 15_000, 2),
    (15_000, 20_000, 8),  # update + antivirus scan + shader compile
]

QUANTUM = 2.0            # time slice for Round Robin / fair scheduler
