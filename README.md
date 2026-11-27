# Parallel Processing — Homework 1: Locks, Contention and Amdahl's Law

**Course:** Parallel Processing (Dr. Farshad Khunjush)  
**Student:** Abbas Mehrbaniyan — 40433297 (`abbas.mrbn@gmail.com`)  
**Latest Authoritative Report:** `Report.pdf` (SHA-256: `d4f16604c5b1c41a97e6b87cb14ab48293d471460cddb520aba7dfa7f0c65352`, 40 pages, exported `2026-11-27 18:22:41 +0330`)  
**Pre-Sweep Predictions:** `PREDICTIONS.md` (commit `f4068f5921359e835381d950174dd533f2ace953`, SHA-256: `a453922c39c690c35f6575d8b9af8ea4778fdea1fa1f979d8270da73e3d00991`)

## Repository Layout, Implementation Generations & Chronology

All measurements were collected on an Intel Core i7-4790 (4 physical cores / 8 SMT threads, `H=8`, single socket, CPU affinity `0-7`) under Ubuntu/WSL2 (`6.18.58.1-microsoft-standard-WSL2`, `/usr/lib/linux-tools-6.8.0-151/perf`).

### Chronological Experiments
1. **2026-11-16 02:25:40 +0330** — Initial commit `f4068f5` recorded `PREDICTIONS.md` (`a453922c...`), `Makefile`, and `src/`.
2. **2026-11-23 22:53:25 – 23:23:09 +0330** — Preliminary full sweep (browser/apps open; excluded from the report). Archived in `../HW1_Archive/preliminary_sweep_20261123/`.
3. **2026-11-24 01:19:31 – 01:48:13 +0330** — Comparison full sweep in `overnight_run_20261124_010912/` (`F_measured = 0.5084, 0.1018`; 6 ticket timeouts at `N=16`).
4. **2026-11-26 23:09 – 23:39 +0330** — Diagnostic microbenchmarks (`E1`–`E12`) in `extra_results/` (5 original ZIP archives preserved).
5. **2026-11-27 00:47:12 – 01:16:21 +0330** — **Primary sweep** (browser, Telegram, Windscribe, heavy apps closed) in `main_sweep_20261127/` (`F_measured = 0.5105, 0.1047`; 6 ticket timeouts at `N=16`).
6. **2026-11-27 02:46:28 +0330** — Fairness & hand-off control follow-up (`120/120` passing runs, `tracked` vs `clean`) in `fairness_followup_results/20261127_024628_774399.zip`.
7. **2026-11-27 16:17:56 – 16:23:44 +0330** — Timed-region `SIGALRM` (60 s) timeout verification for all 6 `N=16` ticket runs in `timeout_followup_results/20261127_161756_881417.zip`.
8. **2026-11-27 17:43:35 – 17:46:34 +0330** — **63-trial measurement-protocol verification** (`6` calibration + `27` no-lock race + `30` corrected 3-party-barrier Peterson runs; `63/63` complete, `0` timeouts) in `compliance_followup_results/20261127_174334_464065.zip` (summaries tracked in `compliance_followup_results/20261127_174334_464065/`), plotted by `extra_experiments/plot_compliance_followup.py` into `figures/compliance_followup/`.
9. **Pending Final Clean Full Sweep** — Prepared to run via `make sweep` into a unique `corrected_sweep_results/final_full_<timestamp>/` directory (results pending manual user execution).

### Three Benchmark Implementation Generations
- **Original (`src/benchmark.c`, SHA-256 `cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1`):** Used for `main_sweep_20261127/` and `overnight_run_20261124_010912/` (preserved byte-for-byte unchanged).
- **Intermediate Stage-1 (`src/compliance_measurement.patch` `214fdb08...` -> `benchmark_corrected.c` `94316a34...`):** Adds 3-party Peterson barrier + `pet_go_signal` + timed-region `getrusage` and 60 s `SIGALRM` deadlines across all modes. Used for the completed 63-trial compliance follow-up (`extra_experiments/compliance_followup.py`).
- **Final Clean Stage-2 (`src/final_sweep_clean.patch` `4b737703...` on Stage-1 -> `benchmark_final.c` `11c8afa3...`):** Removes `atomic_exchange_explicit(&fair_previous, ...)` and `atomic_fetch_add_explicit(&handoff_transitions, ...)` from fairness/hand-off critical sections, adds post-timer shared-state reconstruction and verification (`total`, all 64 `hist` buckets, `max_score`) outside `alarm(0)`, fixes the signal-handler `write()` `-Wunused-result` warning safely, and emits `nvcsw`/`nivcsw` across all modes. Built and executed by `make sweep`.

### Key Directories & Files
- `src/` — Immutable `benchmark.c`, Stage-1 (`compliance_measurement.patch`) and Stage-2 (`final_sweep_clean.patch`) patches, `build_corrected.py`, `run_experiments.py`, `validate.py`, `plot_results.py`, `collect_results.py`, `preflight.py`, `check_perf.sh`.
- `Makefile` — Safe targets (`all`, `corrected`, `corrected-asm`, `final-build`, `final-asm`, `preflight`, `sweep`, `sweep-original`, `plots`, `validate`, `collect`, `asm`, `clean`).
- `analysis/benchmark.s` & `hardware/` — Historical `-O2` assembly and host topology/probe captures.
- `main_sweep_20261127/` & `overnight_run_20261124_010912/` — Self-contained primary and comparison sweep snapshots.
- `figures/` — Presentation plots (`figures/main_sweep_20261127/`, `figures/diagnostics/`, `figures/compliance_followup/`).
- `extra_experiments/` — `plot_main_sweep.py`, `plot_diagnostics.py`, `fairness_followup.py`, reconstructed `plot_fairness_followup.py`, `timeout_followup.py`, `compliance_followup.py`, `plot_compliance_followup.py`.
- `extra_results/`, `fairness_followup_results/`, `timeout_followup_results/`, `compliance_followup_results/` — Diagnostic and verification archives/summaries.
- `docs/` — Original assignment (`docs/ASSIGNMENT_ORIGINAL.md`) and consolidated validation/methodology guide (`docs/VALIDATION.md`).

## Build & Reproducibility Commands

### Build & Inspect Hardware (No Benchmarks)

```bash
pip install -r requirements.txt
make                 # Compile original src/benchmark and src/benchmark_nopause
make corrected       # Build Stage-1 compliance binary (used by compliance_followup.py)
make final-build     # Build Stage-2 finalized full-sweep binary -> build/benchmark_final{,_nopause}
make final-asm       # Emit build/benchmark_final.s (-O2 -g -DUSE_PAUSE)
make preflight       # Inspect CPU topology, affinity mask, and perf availability
bash src/check_perf.sh
```

### Validate & Plot Recorded Data (Non-Destructive)

```bash
make validate DATA_DIR=main_sweep_20261127/data
make plots DATA_DIR=main_sweep_20261127/data OUT_DIR=/tmp/main_sweep_plots
python3 extra_experiments/plot_main_sweep.py --raw main_sweep_20261127 --out /tmp/main_sweep_report_plots
python3 extra_experiments/plot_diagnostics.py --raw extra_results --out /tmp/diagnostic_plots
python3 extra_experiments/plot_fairness_followup.py --raw fairness_followup_results/20261127_024628_774399.zip --out /tmp/fairness_followup_plots
python3 extra_experiments/plot_compliance_followup.py --main main_sweep_20261127 --raw compliance_followup_results/20261127_174334_464065.zip --out /tmp/compliance_followup_plots
```

*Note:* `extra_experiments/plot_fairness_followup.py` is a **reconstructed** plotter created from the archived `medians.csv` schema in `fairness_followup_results/20261127_024628_774399.zip` and Report captions D8–D10; the original script referenced during report drafting was unavailable.

### Final Clean 282-Trial Full Sweep (Isolated Output, Pending Manual Execution)

```bash
python3 src/run_experiments.py --full --final --dry-run
HW1_PERF_BIN=/usr/lib/linux-tools-6.8.0-151/perf taskset -c 0-7 make sweep
```

Once `make sweep` completes in `corrected_sweep_results/<session>/`, validate, plot, and package cleanly:

```bash
make validate SESSION=corrected_sweep_results/<session>
make plots SESSION=corrected_sweep_results/<session>
make collect SESSION=corrected_sweep_results/<session>
```

### Safe Original-Protocol Reproduction

`make sweep-original` copies only preserved original files from `main_sweep_20261127/` (plus `PREDICTIONS.md`) into a fresh isolated `original_protocol_runs/orig_full_<timestamp>/` directory without ever modifying `main_sweep_20261127/` or `overnight_run_20261124_010912/`.

See [`docs/VALIDATION.md`](docs/VALIDATION.md) for checksums, WSL2 `perf`/governor/socket limitations, and validation rules.
