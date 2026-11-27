#!/usr/bin/env bash
# Non-destructive diagnostic for Linux perf and (where applicable) WSL2 PMU exposure.
# This script never modifies kernel settings, CPU affinity, or existing benchmark data.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTDIR="$ROOT/diagnostics"
mkdir -p "$OUTDIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="$OUTDIR/perf_check_${STAMP}.txt"
exec > >(tee "$OUT") 2>&1
printf 'Perf diagnostics: %s\n' "$(date -Is)"
printf 'Machine: %s\n' "$(uname -a)"
printf '\n=== Environment ===\n'
if grep -qi microsoft /proc/version 2>/dev/null; then echo 'Environment: WSL or Microsoft Linux kernel'; else echo 'Environment: no Microsoft kernel marker'; fi
printf 'CPU model: '; grep -m1 'model name' /proc/cpuinfo 2>/dev/null || true
printf 'perf_event_paranoid: '; cat /proc/sys/kernel/perf_event_paranoid 2>/dev/null || echo 'unavailable'
printf 'PMU devices: '; ls -1 /sys/bus/event_source/devices/ 2>/dev/null | tr '\n' ' '; printf '\n'
printf 'Kernel PMU clues:\n'; (dmesg 2>/dev/null | grep -Ei 'perf.*(pmu|counter)|pmu.*(perf|virtual)|software events only' | tail -15) || echo 'dmesg not accessible (non-fatal)'
printf '\n=== perf executable ===\n'
PERF_EXE="$(python3 -c 'import sys; sys.path.insert(0, "'"$ROOT"'/src"); from run_experiments import find_perf_binary; print(find_perf_binary() or "")')"
if [ -z "$PERF_EXE" ]; then
 echo 'No runnable perf binary was found (the WSL /usr/bin/perf wrapper does not count).'
 echo 'Try: sudo apt install linux-tools-6.8.0-151 (adapt version to your Ubuntu packages).'
else
 echo "Actual executable: $PERF_EXE"
 "$PERF_EXE" --version || true
 printf '\n=== Event-by-event probes (not benchmark results) ===\n'
 for ev in task-clock context-switches cycles instructions cache-misses; do
  echo "---- $ev ----"
  if [ "$ev" = context-switches ]; then
    "$PERF_EXE" stat -e "$ev" -- python3 -c 'import time; [time.sleep(.01) for _ in range(25)]'
  else
    "$PERF_EXE" stat -e "$ev" -- python3 -c 'sum(i*i for i in range(3000000))'
  fi
  echo "exit code: $?"
 done
 echo '---- all events together ----'
 "$PERF_EXE" stat -e task-clock,context-switches,cycles,instructions,cache-misses -- python3 -c 'sum(i*i for i in range(3000000))'
 echo "exit code: $?"
 echo 'IMPORTANT: context-switches:u = 0 is NOT a valid kernel context-switch count. '
 echo 'The sweep runner will use the internal getrusage fallback in that situation.'
fi
printf '\nSaved diagnostic log: %s\n' "$OUT"
