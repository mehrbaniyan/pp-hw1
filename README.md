# Parallel Processing HW1: Locks, Contention and Amdahl's Law

**Student:** Abbas Mehrbaniyan (40433297)  
**Repository:** https://github.com/mehrbaniyan/pp-hw1  
**Deliverables:** `Report.docx` / `Report.pdf` (final report) and `PREDICTIONS.md` (pre-Task-4 predictions preserved from the initial Git commit)

## Environment

All measurements ran on an Intel Core i7-4790 (4 physical cores / 8 SMT threads, `H = 8`, single socket, pinned with `taskset -c 0-7`) under Ubuntu on WSL2 (`6.18.58.1-microsoft-standard-WSL2`).

## Project Layout

- `src/` and `Makefile` — Original benchmark (`src/benchmark.c`), two stage patches (`compliance_measurement.patch` and `final_sweep_clean.patch`), experiment runner, validator, plotters, and session collector. Exact source and patch checksums are stored in `build/source_hashes.json`.
- `build/` and `analysis/` — Generated final C source (`benchmark_final.c`), compiler log, source hashes, and `-O2` assembly snapshots (`analysis/benchmark.s`, `build/benchmark_final.s`).
- `corrected_sweep_results/final_full_20261127_185820_726697/` — Finalized 282-trial full sweep (`F_measured = 0.5098` and `0.1021`, `339` raw `perf` logs, command log, and verified fairness/hand-off final state).
- `figures/final_sweep/` — Presentation plots and derived summary CSVs for the final sweep.
- `main_sweep_20261127/` and `overnight_run_20261124_010912/` — Earlier unpatched primary and comparison full sweeps kept for historical comparison (with plots in `figures/main_sweep_20261127/`).
- `extra_results/`, `fairness_followup_results/`, `timeout_followup_results/`, and `compliance_followup_results/` — Diagnostic microbenchmarks (`E1`–`E12`), fairness/hand-off control runs (`120/120`), 60 s `SIGALRM` timeout checks (`6/6` ticket `N=16`), and Stage-1 protocol verification runs (`63/63`).
- `extra_experiments/` — Plotting and follow-up scripts (`plot_final_sweep.py` forwards to `plot_main_sweep.py`; `plot_fairness_followup.py` is reconstructed from archived `medians.csv` and report captions because the original drafting script was unavailable).
- `docs/ASSIGNMENT_ORIGINAL.md` — Original homework specification.

## Benchmark Build Stages

1. **Original (`src/benchmark.c`)** — Unchanged source used in the earlier full sweeps.
2. **Stage 1 (`src/compliance_measurement.patch`)** — Adds a 3-party Peterson barrier with an atomic start signal, timed-region `getrusage()`, and a 60 s `SIGALRM` deadline; used in the 63-trial compliance follow-up.
3. **Stage 2 (`src/final_sweep_clean.patch`)** — Removes transition-counting atomics from the fairness/hand-off critical sections, adds post-timer shared-state verification (`total`, all `hist` buckets, `max_score`), fixes the signal-handler `write()` warning, and records voluntary/involuntary switches across all modes; used in `final_full_20261127_185820_726697/`.

## Useful Commands

```bash
pip install -r requirements.txt

# Build & inspect (no benchmarks)
make                 # original src/benchmark and src/benchmark_nopause
make final-build     # finalized build -> build/benchmark_final{,_nopause}
make final-asm       # emit build/benchmark_final.s
make preflight       # check CPU topology, affinity mask, and perf
bash src/check_perf.sh

# Validate, plot, and package recorded data
make validate DATA_DIR=corrected_sweep_results/final_full_20261127_185820_726697/data
make validate DATA_DIR=main_sweep_20261127/data
make plots SESSION=corrected_sweep_results/final_full_20261127_185820_726697
python3 extra_experiments/plot_final_sweep.py --raw corrected_sweep_results/final_full_20261127_185820_726697 --out build/final_plots
make collect SESSION=corrected_sweep_results/final_full_20261127_185820_726697

# Dry-run or run sweeps (isolated directories, never overwrites existing snapshots; perf auto-detected or override via HW1_PERF_BIN)
python3 src/run_experiments.py --full --final --dry-run
taskset -c 0-7 make sweep
taskset -c 0-7 make sweep-original
```

## Notes & Platform Limitations

- Under WSL2 (`kernel.perf_event_paranoid = 2`), `perf` measures whole-process `:u` events (`task-clock`, `cycles`, `instructions`, `cache-misses`), including post-timer correctness checks. Kernel `context-switches:u = 0` is discarded in favor of timed-region `getrusage()` (`csw`, `nvcsw`, `nivcsw`).
- CPU frequency `scaling_governor` and multi-socket placement (`different_socket`) are unavailable on this WSL2 / single-socket i7-4790 machine.
- `src/validate.py` verifies `282/282` completeness, calibration tolerance (`±0.05`), `serial >= 2 s`, `10/10` `seq_cst` Peterson, pinned hand-off CPU placement, and post-timer fairness/hand-off shared-state checks on the finalized sweep (legacy sweeps mark fairness/hand-off state checks as not recorded rather than passing).
