# Validation, Methodology & Limitations

This document consolidates the validation checks, WSL2 performance-counter notes, three benchmark build generations, and known limitations for the HW1 experimental package.

## 1. Authoritative Deliverables & Checksums

- **Latest authoritative report:** `Report.pdf`
  - SHA-256: `d4f16604c5b1c41a97e6b87cb14ab48293d471460cddb520aba7dfa7f0c65352` (`40` pages, Microsoft Word 2024 export `2026-11-27 18:22:41 +0330`).
- **Pre-sweep predictions:** `PREDICTIONS.md`
  - Git commit: `f4068f5921359e835381d950174dd533f2ace953` (`2026-11-16 02:25:40 +0330`)
  - SHA-256: `a453922c39c690c35f6575d8b9af8ea4778fdea1fa1f979d8270da73e3d00991` (`6,813` bytes)
- **Original measured benchmark source (preserved unchanged):**
  - `src/benchmark.c`: `cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1`
- **Stage-1 compliance build (used for the 63-trial verification):**
  - `src/compliance_measurement.patch`: `214fdb08ee7de845f3bd48ee35eb822c042f1e9aac985ebba35d285eafc775a1`
  - Generated `benchmark_corrected.c`: `94316a347c922f7672d491bfd473c663fb20d33c51949273c562233f652aebfc`
- **Stage-2 finalized clean full-sweep build (`--stage final` / `make sweep`):**
  - `src/final_sweep_clean.patch`: `4b73770325b9761e59093e30577b473fa5e0ae0e8df295d2246f137e63d3c079`
  - Generated `benchmark_final.c`: `11c8afa326eaf893f010410839d7c2224d8e8eaa6ac76f3770fab267ffd3d9fc`

## 2. Recorded Experimental Datasets & Follow-Ups

| Session | Location | Window (`+0330`) | Summary / Status |
|---|---|---|---|
| Preliminary | `../HW1_Archive/preliminary_sweep_20261123/` | `2026-11-23 22:53–23:23` | `F_measured = 0.5029 / 0.0953`; excluded from report (apps open) |
| Comparison | `overnight_run_20261124_010912/` | `2026-11-24 01:19–01:48` | `282` trials (`F_measured = 0.5084 / 0.1018`; 6 ticket timeouts at `N=16`) |
| Diagnostics | `extra_results/` (5 original ZIPs) | `2026-11-26 23:09–23:39` | Mechanism tests `E1`–`E12` (Appendix A) |
| **Primary** | `main_sweep_20261127/` | `2026-11-27 00:47–01:16` | **`282` trials (`F_measured = 0.5105 / 0.1047`; 6 ticket timeouts at `N=16`)** |
| Fairness control | `fairness_followup_results/20261127_024628_774399.zip` | `2026-11-27 02:46` | `120/120` passing runs (`tracked` vs `clean`, post-timer state check) |
| Timeout follow-up | `timeout_followup_results/20261127_161756_881417.zip` | `2026-11-27 16:17–16:23` | `6/6` `N=16` ticket runs terminated via 60 s `SIGALRM` (`rc=124`) |
| Protocol verification | `compliance_followup_results/20261127_174334_464065.zip` | `2026-11-27 17:43–17:46` | `63/63` trials (`6` calib, `27` race, `30` Peterson: `4/10`, `7/10`, `10/10`) |
| **Finalized sweep** | `corrected_sweep_results/final_full_<timestamp>/` | **Pending** | Not yet executed; awaits manual `make sweep` after review |

### Validation Behavior Across Dataset Generations

- **Legacy datasets (`main_sweep_20261127/`, `overnight_run_20261124_010912/`):** `src/validate.py` verifies `282/282` completeness (`150` main, `6` serial `>= 2.0 s`, `27` race, `30` Peterson with `10/10` `seq_cst`, `30` fairness, `12` pause, `9` hand-off, `18` false sharing `ok=1`), pinned `cpu0/cpu1 == observed_cpu0/1` (`observed_end0/1`), calibration `±0.05`, and non-timeout `main` correctness. Legacy datasets omit `fairness`/`handoff` shared-state verification (`fairness_state_verified: null`, status `not_recorded_in_legacy_dataset`).
- **Finalized clean full sweeps (`--stage final` / `make sweep`):** `src/validate.py` additionally enforces full post-timer shared-state verification (`ok == 1`, `actual_total == expected_total`, `actual_hist == expected_hist`, `max_score == expected_max`, non-zero exit preservation on failures) across all `30` fairness and `9` hand-off runs, while confirming `transitions` and `ns_per_transition` remain empty/unavailable rather than `0`.

Read-only validation command (never modifies `VALIDATION.json`):

```bash
python3 src/validate.py --data main_sweep_20261127/data --no-write
```

## 3. Clean Final Sweep Protocol (`src/final_sweep_clean.patch`)

Compared to Stage-1 (`src/compliance_measurement.patch`), the finalized build adds:
1. **Clean fairness & hand-off critical sections:** Removes `atomic_exchange_explicit(&fair_previous, ...)` and `atomic_fetch_add_explicit(&handoff_transitions, ...)` from `fair_worker()`.
2. **Post-timer shared-state check:** Reconstructs `expected.total`, `expected.hist[0..63]`, and `expected.max_score` outside `now_sec()` and `alarm(0)`, returning `!ok`.
3. **Warning-free signal timeout handler:** Replaces `(void)write(...)` with `if (write(...) < 0) {}` (async-signal-safe, zero GCC `-Wall -Wextra` warnings).
4. **Uniform `nvcsw`/`nivcsw` & strict error/timeout preservation:** No retry on `SIGALRM`, worker start (`TIMED_REGION_START`), or correctness failures; perf fallback triggers only on confirmed pre-region launch failure and logs the initial failed command, return code, and stderr.

## 4. Known Limitations

1. **WSL2 `perf` `:u` scope:** Under `kernel.perf_event_paranoid=2` in WSL2, `/usr/lib/linux-tools-6.8.0-151/perf` reports `task-clock:u`, `cycles:u`, `instructions:u`, `cache-misses:u` (whole process including serial setup/verification), whereas `context-switches:u = 0` is unreliable and discarded in favor of timed-region `getrusage()` (`csw`, `nvcsw`, `nivcsw`).
2. **Single socket & unavailable governor:** Intel Core i7-4790 has 1 physical socket (`different_socket` placement unavailable), and WSL2 omits `/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor`.
3. **Original `extra_experiments/plot_fairness_followup.py` unavailable:** Reconstructed in `extra_experiments/plot_fairness_followup.py` solely from `fairness_followup_results/20261127_024628_774399.zip` (`medians.csv`) and report captions D8–D10.
4. **Pending final clean sweep:** The `282`-trial final sweep configuration matrix is prepared and statically verified (`--dry-run` + compilation + `-O2` assembly), with execution intentionally deferred to manual post-review runs.
