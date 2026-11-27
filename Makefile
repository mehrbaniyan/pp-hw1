CC ?= gcc
CFLAGS ?= -O2 -g -std=c11 -Wall -Wextra -Wno-unused-variable -pthread -DUSE_PAUSE
LDFLAGS ?= -pthread -lm
DATA_DIR ?= main_sweep_20261127/data
OUT_DIR ?=
SESSION ?=
.PHONY: all corrected corrected-asm final-build final-asm quick sweep sweep-original plots validate preflight asm collect clean

all: src/benchmark src/benchmark_nopause

corrected:
	python3 src/build_corrected.py --build-dir build --stage intermediate --cc $(CC)

corrected-asm:
	python3 src/build_corrected.py --build-dir build --stage intermediate --asm --cc $(CC)

final-build:
	python3 src/build_corrected.py --build-dir build --stage final --cc $(CC)

final-asm:
	python3 src/build_corrected.py --build-dir build --stage final --asm --cc $(CC)

src/benchmark: src/benchmark.c
	$(CC) $(CFLAGS) $< -o $@ $(LDFLAGS)

src/benchmark_nopause: src/benchmark.c
	$(CC) $(filter-out -DUSE_PAUSE,$(CFLAGS)) $< -o $@ $(LDFLAGS)

preflight:
	python3 src/preflight.py

quick: final-build
	python3 src/run_experiments.py --quick --final

sweep: final-build
	python3 src/run_experiments.py --full --final

sweep-original:
	@set -e; \
	ORIG_DIR="original_protocol_runs/orig_full_$$(date +%Y%m%d_%H%M%S)"; \
	mkdir -p "$$ORIG_DIR/src"; \
	cp -p main_sweep_20261127/Makefile "$$ORIG_DIR/Makefile"; \
	cp -p PREDICTIONS.md "$$ORIG_DIR/PREDICTIONS.md"; \
	cp -p main_sweep_20261127/src/*.c main_sweep_20261127/src/*.py main_sweep_20261127/src/*.sh "$$ORIG_DIR/src/"; \
	(cd "$$ORIG_DIR" && $(MAKE) CC=$(CC) all && python3 src/run_experiments.py --full)

plots:
	@DATA_TARGET="$(if $(SESSION),$(SESSION)/data,$(DATA_DIR))"; \
	DEFAULT_OUT="$(if $(SESSION),$(SESSION)/figures,/tmp/hw1_plots)"; \
	OUT_TARGET="$(if $(OUT_DIR),$(OUT_DIR),$$DEFAULT_OUT)"; \
	TABLE_TARGET="$(if $(SESSION),$(SESSION)/data,$$OUT_TARGET)"; \
	python3 src/plot_results.py --data "$$DATA_TARGET" --out "$$OUT_TARGET" --table-out "$$TABLE_TARGET"

validate:
	@DATA_TARGET="$(if $(SESSION),$(SESSION)/data,$(DATA_DIR))"; \
	python3 src/validate.py --data "$$DATA_TARGET" --no-write

asm:
	mkdir -p build
	$(CC) $(CFLAGS) -S src/benchmark.c -o build/benchmark_orig.s

collect:
	@test -n "$(SESSION)" || (echo "Specify SESSION=corrected_sweep_results/<session_dir>"; exit 2)
	python3 src/collect_results.py --session "$(SESSION)"

clean:
	rm -f src/benchmark src/benchmark_nopause
	rm -rf build/
