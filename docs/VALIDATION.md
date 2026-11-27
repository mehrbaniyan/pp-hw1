# Validation, Methodology & Limitations

This document consolidates the validation checks, WSL2 performance-counter notes, follow-up protocols, and known limitations for the HW1 experimental package.

## 1. Authoritative Deliverables & Checksums

- **Timeout-verified report:** `Report.docx`  
  - SHA-256: `7e8dedd35edee8b3aa7a1118dbc72c0c2a9ff21a716b6332cbc5787f0344a446` (`13,678,584` bytes)
  - Note: `Report.docx` currently embeds 47 unreferenced legacy PNG images inside `word/media/` (`~6.60 MiB` uncompressed / `~5.97 MiB` compressed) alongside the 22 referenced images; those images are preserved untouched during cleanup.
- **Pre-sweep predictions:** `PREDICTIONS.md`  
  - Git commit: `f4068f5921359e835381d950174dd533f2ace953` (`2026-11-16 02:25:40 +0330`)  
  - SHA-256: `a453922c39c690c35f6575d8b9af8ea4778fdea1fa1f979d8270da73e3d00991` (`6,813` bytes)
- **Canonical benchmark source:** `src/benchmark.c` (`cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1`), `src/run_experiments.py` (`0eb80d3a170bb87506ba1cede38708ca99f7ee1fe140157ac02f14c47dee493c`), `Makefile` (`91d24dc43232d8dc079d76eb74bae04f9ffadd1228479518b27df24cfa856e7a`).

## 2. Validated Sweep Snapshots

| Session | Directory | Window (`+0330`) | `F_measured` (`0.5` / `0.1`) | `VALIDATION.json` | Status |
|---|---|---|---|---|---|
| Preliminary | `../HW1_Archive/preliminary_sweep_20261123/` | `2026-11-23 22:53–23:23` | `0.5029` / `0.0953` | `core_checks_pass=True`, `6` timeouts | Excluded from report (apps open) |
| Comparison | `overnight_run_20261124_010912/` | `2026-11-24 01:19–01:48` | `0.5084` / `0.1018` | `core_checks_pass=True`, `6` timeouts | Cited comparison sweep |
| **Primary** | `main_sweep_20261127/` | `2026-11-27 00:47–01:16` | `0.5105` / `0.1047` | `core_checks_pass=True`, `6` timeouts | **Primary report dataset** |

Both `main_sweep_20261127/` and `overnight_run_20261124_010912/` contain 150 `main.csv` rows (144 passing `ok=1` trials + 6 `ticket` timeouts at `N=16`), 6 serial runs (`>= 2.0 s`), 27 race runs, 30 Peterson runs (`1/10` plain, `2/10` volatile, `10/10` `seq_cst` in main sweep), 30 fairness runs, 12 pause runs, 18 false-sharing runs, 9 handoff runs, and 339 per-run logs in `data/perf/`.

To validate a snapshot without running benchmarks:

```bash
python3 src/validate.py --data main_sweep_20261127/data --no-write
```

*(Note: `make validate DATA_DIR=...` defaults to `main_sweep_20261127/data` with `--no-write`; `make plots DATA_DIR=... OUT_DIR=...` accepts an explicit target directory without needing root `data/` restored.)*

## 3. Diagnostic, Compliance & Follow-Up Verification

- **Measurement-protocol compliance patch (`src/compliance_measurement.patch`, `src/build_corrected.py`):**
  - Preserves `src/benchmark.c` byte-for-byte (`cc70844b...`); generates `build/benchmark_corrected.c` (`94316a347c922f7672d491bfd473c663fb20d33c51949273c562233f652aebfc`) with 3-party barrier + `pet_go_signal` + post-barrier `getrusage`/`CLOCK_MONOTONIC` timing in `peterson()`, and async-signal-safe 60 s `SIGALRM` deadlines across `bench`, `calibrate`, `peterson`, `fairness`, and `false_sharing`.
  - Consolidated targeted 63-trial runner: `extra_experiments/compliance_followup.py` (writes to `compliance_followup_results/<timestamp>/` and `.zip`; supports `--dry-run`).
  - Future `make sweep` runs `src/run_experiments.py --full --corrected`, enabling `perf` across all modes, avoiding silent retries on `SIGALRM` (`rc=124` / `PARALLEL_TIMEOUT: SIGALRM`) or correctness failures, and writing to `corrected_sweep_results/full_<timestamp>/`.
  - The existing `main_sweep_20261127/` dataset remains the primary dataset; all corrected follow-up outputs are separate protocol-verification experiments.

- **November 26 diagnostics (`extra_results/`):** All 5 original archives (`20261126_230908_756894.zip`, `20261126_231006_374620.zip`, `20261126_231759_521149.zip`, `20261126_232259_342267.zip`, `20261126_233932_410724.zip`) are preserved intact in `extra_results/`, alongside extracted `summary.csv`, `commands.jsonl`, `runs.jsonl`, `metadata.json`, `environment/`, `compile/`, and non-trace logs. Large redundant extracted traces (`E1/overlap_*.txt`, `E6/sample_*.txt`) and `build/` artifacts were moved to `../HW1_Archive/extra_results_extracted_redundant/` after SHA-256 verification against the ZIPs.
- **Fairness & hand-off follow-up (`fairness_followup_results/20261127_024628_774399.zip`):** 120/120 runs passed (`tracked` vs `clean` builds with full shared-state verification). Extract with `unzip fairness_followup_results/20261127_024628_774399.zip -d fairness_followup_results/`.
- **60-second timed-region timeout verification (`timeout_followup_results/20261127_161756_881417.zip`):** Re-executed all 6 `main_sweep_20261127` `ticket` `N=16` configurations (`F=0.5, W=1, iters=22728971` and `F=0.1, W=9, iters=4986545`) using `extra_experiments/timeout_followup.py` + `extra_experiments/timeout_region.patch`. All 6 runs terminated cleanly via `internal_alarm` (`SIGALRM`, exit code `124`, `alarm_marker=1`, `external_watchdog_timeouts=0`, `process_wall_s ≈ 60.017–60.021 s`).

## 4. Known Limitations & Stale Reference Notes

1. **WSL2 perf event scope (`:u`):** Under `kernel.perf_event_paranoid=2` in WSL2, `/usr/lib/linux-tools-6.8.0-151/perf` provides `task-clock:u`, `cycles:u`, `instructions:u`, and `cache-misses:u`, whereas `context-switches:u` reports `0`. The runner automatically discards `context-switches:u` and records process `getrusage()` voluntary + involuntary context switches (`csw`), alongside timed-region `region_csw` and `region_task_clock_ms`.
2. **Single socket & unavailable governor:** The Intel i7-4790 has 1 physical socket (`different_socket` placement is `N/A`), and WSL2 does not expose `/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor`.
3. **Watchdog vs timed-region alarm:** In the original `src/run_experiments.py` sweep, a 75-second external process-group watchdog protected each invocation; `timeout_followup_results/20261127_161756_881417.zip` separately verified the 60-second timed-region `SIGALRM` limit.
4. **Reconstructed follow-up plotting script (`extra_experiments/plot_fairness_followup.py`):** The original `extra_experiments/plot_fairness_followup.py` script referenced in `Report.docx` and `figures/fairness_followup/` were missing from the repository and backups. A clearly labeled **reconstructed** plotter (`extra_experiments/plot_fairness_followup.py`) has been provided using `fairness_followup_results/20261127_024628_774399.zip` (`medians.csv`) and Report.docx D8–D10 captions. It does not claim to be the original script; Figures D8–D10 embedded in `Report.docx` remain preserved untouched.
5. **Exact `Report.docx` text correction pending separate Word pass:** Update the command note in Section 2.3 (paragraph citing `plot_fairness_followup.py`) to reflect the reconstructed plotter status and note that the original script was unavailable.
