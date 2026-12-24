# Common tasks. `make help` lists them.

PORT ?= 8765

.PHONY: help demo workbench deps native test test-all paper-numbers quick-check format format-check clean

help:
	@echo 'make demo          guided demonstration on http://127.0.0.1:$(PORT)/demo (Python only)'
	@echo 'make workbench     full workbench; builds the C++ engines on first use'
	@echo 'make deps          install compiler, Boost and Z3 for the native mode'
	@echo 'make native        build all C++ engines'
	@echo 'make test          smoke tests (Python standard library only)'
	@echo 'make test-all      complete suite (needs the native engines and Node.js)'
	@echo 'make paper-numbers recompute the numbers quoted in the paper (ARGS=--quick: under a minute)'
	@echo 'make quick-check   short native regression run'
	@echo 'make format        reformat sources; format-check only reports'
	@echo 'make clean         remove build output, caches and results/'
	@echo 'Set PORT=8766 to use another port; OPEN=1 also opens the page in the browser.'

demo:
	$(if $(OPEN),TIMESEC_OPEN=1 )bash tool/run_aamas_demo.sh $(PORT)

workbench:
	bash tool/run_workbench.sh --port $(PORT)

deps:
	bash scripts/install-deps.sh

native:
	bash tool/native/BUILD_NATIVE.sh
	bash tool/bmc_archive/BUILD_ARCHIVE_EXTENDED.sh
	bash tool/build_nested_native.sh

test:
	bash tool/test_smoke.sh

test-all:
	cd tool && python3 -m unittest discover -s tests -p 'test_*.py'

paper-numbers:
	python3 tool/experiments/paper_numbers.py $(ARGS)

quick-check:
	bash tool/quick_check.sh

format:
	bash tool/format.sh

format-check:
	bash tool/format.sh --check

clean:
	rm -rf tool/native/bin tool/bmc_archive/bin tool/native/validation/build results
	rm -f tool/native/src/*/smtreach4tis tool/bmc_archive/*/*/smtreach4tis
	find tool -name '*.o' -delete
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
