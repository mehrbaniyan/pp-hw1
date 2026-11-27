# Figures and output tables (measured data only)

These plots do not assert hardware causation; explanations must use the corresponding raw measurements.

- `figures/speedup_F0.5.png`: Observed speedup for target F=0.5, five locks, and calibrated Amdahl curve
- `figures/karp_flatt_F0.5.png`: Karp–Flatt serial fraction for F=0.5, only N between 2 and H
- `figures/speedup_F0.1.png`: Observed speedup for target F=0.1, five locks, and calibrated Amdahl curve
- `figures/karp_flatt_F0.1.png`: Karp–Flatt serial fraction for F=0.1, only N between 2 and H
- `figures/race_losses_C64.png`: Median percentage lost increments for deliberate race, C=64
- `figures/race_losses_C16.png`: Median percentage lost increments for deliberate race, C=16
- `figures/peterson.png`: Correct counts for each Peterson implementation across ten stress trials
- `figures/fairness.png`: Jain fairness indices, five lock algorithms at H and 2H
- `figures/fairness_ratio.png`: Acquisition count max/min across the five locks
- `figures/pause_comparison.png`: TTAS pause-on/off wall times at H and 2H
- `figures/handoff.png`: Time per acquisition for available measured CPU placements; not a pure cache latency
- `figures/false_sharing.png`: False-sharing elapsed time: packed vs cache-line-padded counters
- `figures/uncontended_overhead.png`: Estimated extra nanoseconds per one-thread lock/unlock from serial comparison
- `figures/calibration_candidates.png`: Measured integer-W candidates, median and min/max

Derived tables: `data/derived_summary.csv`, `data/H_table_F0.5.csv`, `data/H_table_F0.1.csv`, and available `*_medians.csv`.
