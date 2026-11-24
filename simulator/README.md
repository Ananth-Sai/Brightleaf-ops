# Brightleaf Market In-Store Hub Simulator (Module 6)

Standalone Python program that simulates the `BL01` and `BL02` in-store hubs without physical registers. Kept completely separate from the platform code so a real hub could replace it without changing the platform.

## Commands

Run from `brightleaf-ops/`:

```powershell
# 1. Start live simulation (default: 1 business day per minute)
python simulator/sim.py run --days-per-minute 1.0

# 2. Fast-forward N files or all files immediately
python simulator/sim.py run --days-per-minute 0 --max-files 15

# 3. Re-emit an already-sent file (test duplicate idempotency)
python simulator/sim.py re-emit --file TLOG_BL01_000001.xml

# 4. Emit a damaged file (test quarantine handling)
python simulator/sim.py emit-damaged --store BL01

# 5. Process pending inbox/ change files immediately
python simulator/sim.py process-inbox

# 6. Reset live_hub/ state for a fresh demo
python simulator/sim.py reset
```
