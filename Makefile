CC ?= gcc
CFLAGS ?= -O2 -g -std=c11 -Wall -Wextra -Wno-unused-variable -pthread -DUSE_PAUSE
LDFLAGS ?= -pthread -lm
DATA_DIR ?= main_sweep_20261127/data
OUT_DIR ?=
.PHONY: all corrected corrected-asm quick sweep plots validate preflight asm collect clean
all: src/benchmark src/benchmark_nopause
corrected:
	python3 src/build_corrected.py --build-dir build --cc $(CC)
corrected-asm:
	python3 src/build_corrected.py --build-dir build --asm --cc $(CC)
src/benchmark: src/benchmark.c
	$(CC) $(CFLAGS) $< -o $@ $(LDFLAGS)
src/benchmark_nopause: src/benchmark.c
	$(CC) $(filter-out -DUSE_PAUSE,$(CFLAGS)) $< -o $@ $(LDFLAGS)
preflight:
	python3 src/preflight.py
quick: corrected
	python3 src/run_experiments.py --quick --corrected
sweep: corrected
	python3 src/run_experiments.py --full --corrected
plots:
	python3 src/plot_results.py --data $(DATA_DIR) $(if $(OUT_DIR),--out $(OUT_DIR) --table-out $(OUT_DIR),)
validate:
	python3 src/validate.py --data $(DATA_DIR) --no-write
asm:
	mkdir -p analysis
	$(CC) $(CFLAGS) -S src/benchmark.c -o analysis/benchmark.s
collect:
	python3 src/collect_results.py
clean:
	rm -f src/benchmark src/benchmark_nopause analysis/benchmark.s
	rm -rf build/
