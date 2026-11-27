# Task 4: 60-second timed-region timeout follow-up

This add-on is for the original i7-4790 WSL2 machine. Extract into the existing HW1 project root. It does not replace src/benchmark.c, Makefile, Report.docx, or any raw measurements. No recalibration is needed. The generated variant only adds an alarm and diagnostic markers to the parallel fixed-work benchmark path.

## Run

Close the browser and heavy applications, then in WSL:

```bash
cd /mnt/d/PHD/PP/HW1
export PERF=/usr/lib/linux-tools-6.8.0-151/perf
python3 extra_experiments/timeout_followup.py
```

The runner verifies the original source SHA-256, the i7-4790 model and access to CPUs 0–7. It compiles a separate copy with the original Makefile flags. It tries the recorded perf executable and events; if the perf probe fails, it runs without perf and records that fact. For an explicit no-perf run use `--no-perf`, but do not repeat successful runs unnecessarily.

## Fixed configurations

The archived main sweep's six commands (`main_sweep_20261127/data/perf/main_F*_ticket_N16_r*.txt`) specify the following. All cases use C=64, N=16, ticket lock, PAUSE enabled, and taskset CPUs 0–7.

| F target | W | Records | Repetitions |
|---|---:|---:|---:|
| 0.5 | 1 | 22728971 | 3 |
| 0.1 | 9 | 4986545 | 3 |

## Timeout logic

- Install the SIGALRM handler before creating the workers. After the ready barrier, start a 60-second alarm immediately before releasing the workers. Cancel it after joining the workers, before computing the serial correctness reference. The handler writes a fixed marker using write() and exits the entire process with _exit(124).
- A 75-second external process-group watchdog remains a fallback for setup, verification or unexpected errors. Its expiration is recorded separately. Signal delivery is subject to scheduling; a whole-process wall time slightly above 60 seconds does not itself invalidate the region alarm.
- `timeout,internal_alarm` means the program emitted the alarm marker during the timed region, with no completed result and no external watchdog. `timeout,external_watchdog` means the fallback killed the process. `timeout,completed_over_limit` means a completed result exceeded 60 seconds despite the alarm. A successful completed result is checked using the original exact reference comparison. No timing or correctness value is invented for an incomplete run.
- The patch is included for inspection. Do not apply it to the original source; the runner generates the patched copy itself.

## Output

`timeout_followup_results/<timestamp>.zip` contains the six CSV rows (or partial rows if interrupted), raw logs, perf output if available, metadata, hardware output, generated source, patch, binary and compiler log. Upload this ZIP for analysis. Keep the original sweep unchanged. This test verifies the six previously timed-out cases under the corrected deadline; it does not retrospectively modify the original sweep or make the original runner enforce a region alarm.

The supplied script and generated C were syntax-checked, and the status classifier was checked with artificial text inputs. No benchmark was executed by the report assistant; runtime validation takes place on your own WSL machine.
