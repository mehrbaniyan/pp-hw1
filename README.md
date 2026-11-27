# Parallel Processing — Homework 1: Locks, Contention and Amdahl's Law

**Course:** Parallel Processing (Dr. Farshad Khunjush)  
**Student:** Abbas Mehrbaniyan — 40433297 (`abbas.mrbn@gmail.com`)  
**Report:** `Report.docx` (SHA-256: `7e8dedd35edee8b3aa7a1118dbc72c0c2a9ff21a716b6332cbc5787f0344a446`)  
**Pre-Sweep Predictions:** `PREDICTIONS.md` (commit `f4068f5921359e835381d950174dd533f2ace953`, SHA-256: `a453922c39c690c35f6575d8b9af8ea4778fdea1fa1f979d8270da73e3d00991`)

## Repository Layout & Experimental Chronology

All measurements were collected on an Intel Core i7-4790 (4 physical cores / 8 SMT threads, `H=8`, single socket, CPU affinity `0-7`) under Ubuntu/WSL2 (`6.18.58.1-microsoft-standard-WSL2`, `/usr/lib/linux-tools-6.8.0-151/perf`).

1. **2026-11-16 02:25:40 +0330** — Initial commit `f4068f5` recorded `PREDICTIONS.md` (`a453922c...`), `Makefile`, and `src/`.
2. **2026-11-23 22:53:25 – 23:23:09 +0330** — Preliminary full sweep (browser/apps open; excluded from the report). Archived in `../HW1_Archive/preliminary_sweep_20261123/`.
3. **2026-11-24 01:19:31 – 01:48:13 +0330** — Comparison full sweep in `overnight_run_20261124_010912/` (`F_measured = 0.5084, 0.1018`; 6 ticket timeouts at `N=16`).
4. **2026-11-26 23:09 – 23:39 +0330** — Diagnostic microbenchmarks (`E1`–`E12`) in `extra_results/` (5 original ZIP archives preserved).
5. **2026-11-27 00:47:12 – 01:16:21 +0330** — **Primary sweep** (browser, Telegram, Windscribe, heavy apps closed) in `main_sweep_20261127/` (`F_measured = 0.5105, 0.1047`; 6 ticket timeouts at `N=16`).
6. **2026-11-27 02:46:28 +0330** — Fairness & hand-off control follow-up (`120/120` passing runs) in `fairness_followup_results/20261127_024628_774399.zip`.
7. **2026-11-27 16:17:56 – 16:23:44 +0330** — Timed-region `SIGALRM` (60 s) timeout verification for all 6 `N=16` ticket runs in `timeout_followup_results/20261127_161756_881417.zip`.

### Key Directories & Files

- `src/` — C11 benchmark (`benchmark.c`) and Python/shell runner, plotter, validator, collector, and perf probe.
- `Makefile` — Build targets (`all`, `preflight`, `asm`, `plots`, `validate`, `collect`, `sweep`, `clean`).
- `analysis/benchmark.s` & `hardware/` — `-O2` annotated assembly target and host topology/probe captures.
- `diagnostics/` & `evidence/` — Standalone perf diagnostic log and pre-sweep Git prediction proof.
- `main_sweep_20261127/` & `overnight_run_20261124_010912/` — Self-contained primary and comparison sweep snapshots.
- `figures/` — Presentation plots (`figures/main_sweep_20261127/`, `figures/diagnostics/`).
- `extra_experiments/` — Diagnostic, fairness follow-up, timeout verification, and plotting scripts.
- `extra_results/`, `fairness_followup_results/`, `timeout_followup_results/` — Diagnostic and follow-up archives and extracted summaries.
- `docs/` — Original assignment (`docs/ASSIGNMENT_ORIGINAL.md`) and consolidated validation/methodology guide (`docs/VALIDATION.md`).
- `FINAL_DATA_INDEX.md` & `FIGURE_INDEX.md` — Complete data path index and figure catalog.

## Build & Reproducibility Commands

### Build & Inspect Hardware (No Benchmarks)

```bash
pip install -r requirements.txt
make                 # Compile original src/benchmark and src/benchmark_nopause
make corrected       # Apply src/compliance_measurement.patch -> build/benchmark_corrected{,_nopause}
make corrected-asm   # Emit build/benchmark_corrected.s (-O2 -g -DUSE_PAUSE)
make preflight       # Inspect CPU topology, affinity mask, and perf availability
make asm             # Regenerate analysis/benchmark.s from unchanged src/benchmark.c
bash src/check_perf.sh
```

### Validate or Plot Archived Sweeps (Read-Only on Existing Snapshots)

```bash
make validate DATA_DIR=main_sweep_20261127/data
make plots DATA_DIR=main_sweep_20261127/data OUT_DIR=/tmp/main_sweep_plots
python3 extra_experiments/plot_main_sweep.py --raw main_sweep_20261127 --out figures/main_sweep_20261127
python3 extra_experiments/plot_diagnostics.py --raw extra_results --out figures/diagnostics
python3 extra_experiments/plot_fairness_followup.py --raw fairness_followup_results/20261127_024628_774399.zip --out /tmp/fairness_followup_plots
```

*Note:* `extra_experiments/plot_fairness_followup.py` is a **reconstructed** plotter created from the archived `medians.csv` schema and Report.docx D8–D10 captions; the original script referenced during report drafting was unavailable.

### Targeted 63-Trial Measurement-Protocol Compliance Follow-Up

`extra_experiments/compliance_followup.py` verifies calibration (6 trials), no-lock race with perf (27 trials), and corrected 3-party-barrier Peterson timing with perf + 60 s `SIGALRM` (30 trials) in `compliance_followup_results/<timestamp>/` without modifying `main_sweep_20261127/` or `src/benchmark.c`:

```bash
python3 extra_experiments/compliance_followup.py --dry-run
HW1_PERF_BIN=/usr/lib/linux-tools-6.8.0-151/perf taskset -c 0-7 python3 extra_experiments/compliance_followup.py
```

### Extract Follow-Up or Diagnostic Archives When Needed

```bash
unzip -q fairness_followup_results/20261127_024628_774399.zip -d fairness_followup_results/
unzip -q timeout_followup_results/20261127_161756_881417.zip -d timeout_followup_results/
# Large E1/E6 diagnostic traces (overlap_*.txt, sample_*.txt) live inside:
unzip -l extra_results/20261126_233932_410724.zip
unzip -l extra_results/20261126_231006_374620.zip
```

### Future Corrected Full Sweep (Dedicated Directory, Preserves Existing Sweeps)

`make sweep` builds `build/benchmark_corrected{,_nopause}` from `src/compliance_measurement.patch`, enables `perf` across all modes, enforces the 60 s `SIGALRM` deadline, and writes into `corrected_sweep_results/full_<timestamp>/` without overwriting `main_sweep_20261127/` or `overnight_run_20261124_010912/`:

```bash
HW1_PERF_BIN=/usr/lib/linux-tools-6.8.0-151/perf taskset -c 0-7 make sweep
```

To reproduce the original unpatched runner on a historical snapshot layout, copy a clean snapshot such as `main_sweep_20261127/` (using its own `src/` and `Makefile`) into a separate directory. See `docs/VALIDATION.md` for validation criteria, WSL2 `perf`/governor/socket limitations, and `Report.docx` integrity notes.
