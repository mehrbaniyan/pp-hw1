CC ?= gcc
CFLAGS ?= -O2 -g -std=c11 -Wall -Wextra -Wno-unused-variable -pthread -DUSE_PAUSE
LDFLAGS ?= -pthread -lm
.PHONY: all quick sweep plots validate preflight asm collect clean
all: src/benchmark src/benchmark_nopause
src/benchmark: src/benchmark.c
	$(CC) $(CFLAGS) $< -o $@ $(LDFLAGS)
src/benchmark_nopause: src/benchmark.c
	$(CC) $(filter-out -DUSE_PAUSE,$(CFLAGS)) $< -o $@ $(LDFLAGS)
preflight:
	python3 src/preflight.py
quick: all
	python3 src/run_experiments.py --quick
sweep: all
	python3 src/run_experiments.py --full
plots:
	python3 src/plot_results.py
validate:
	python3 src/validate.py
asm:
	mkdir -p analysis
	$(CC) $(CFLAGS) -S src/benchmark.c -o analysis/benchmark.s
collect:
	python3 src/collect_results.py
clean:
	rm -f src/benchmark src/benchmark_nopause analysis/benchmark.s
