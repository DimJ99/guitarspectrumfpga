# guitarspectrumfpga — run `make` or `make help` for the list of targets.

SHELL := /bin/bash

# ---- knobs (override on the command line: make test T=rounder WAVES=1) -------
PY       ?= .venv/bin/python
SIM      ?= verilator        # verilator | icarus
T        ?=                  # testbench name: tb/test_$(T).py
WAVES    ?= 0
SEED     ?=
TESTCASE ?=
PYTEST_ARGS ?=

TOP      ?=                  # RTL top module for lint/synth/impl
PART     ?= xc7a100tcsg324-1 # FPGA part; change to match your board
CLK      ?= clk              # clock port name on $(TOP)
PERIOD   ?= 4.000            # ns; 4.000 = 250 MHz
GENERICS ?=                  # e.g. "N=4096 TAPS=8"
# Vivado: PATH first, else the newest install under ~/tools/Xilinx or /tools/Xilinx
VIVADO_FOUND := $(lastword $(sort $(wildcard \
  $(HOME)/tools/Xilinx/*/Vivado/bin/vivado $(HOME)/tools/Xilinx/Vivado/*/bin/vivado \
  /tools/Xilinx/*/Vivado/bin/vivado /tools/Xilinx/Vivado/*/bin/vivado)))
GTKWAVE  ?= gtkwave
VIVADO   ?= $(or $(shell command -v vivado 2>/dev/null),$(VIVADO_FOUND),vivado)

LINT_FLAGS ?= -Wall -Wno-DECLFILENAME

# ---- derived ------------------------------------------------------------------
SIM      := $(strip $(SIM))
T        := $(strip $(T))
TOP      := $(strip $(TOP))
PART     := $(strip $(PART))
CLK      := $(strip $(CLK))
PERIOD   := $(strip $(PERIOD))
RTL_ALL  := $(shell find rtl \( -name '*.sv' -o -name '*.v' \) 2>/dev/null | sort)
# compile order: packages, then interfaces, then everything else
RTL      := $(filter %_pkg.sv,$(RTL_ALL)) $(filter %_if.sv,$(RTL_ALL)) \
            $(filter-out %_pkg.sv %_if.sv,$(RTL_ALL))
GEN_TAG  := $(if $(strip $(GENERICS)),_$(subst =,,$(subst $() ,_,$(strip $(GENERICS)))))
VIV_OUT  := build/vivado/$(TOP)$(GEN_TAG)
PYSRC    := tools model tb

export SIM WAVES SEED TESTCASE NOTE

.DEFAULT_GOAL := help
.PHONY: help venv mem wns timing-report check lint test test-model waves py-lint fmt synth impl clean

help:
	@echo "Setup"
	@echo "  make venv                    create .venv and install requirements.txt"
	@echo ""
	@echo "  make mem                     write rtl/rom/ from the Python model"
	@echo ""
	@echo "Check"
	@echo "  make test-model              pytest the Python model (model/test_*.py)"
	@echo "  make test                    run every RTL testbench (tb/test_*.py)"
	@echo "  make test T=rounder          run tb/test_rounder.py only"
	@echo "       WAVES=1 SIM=icarus SEED=123 TESTCASE=basic PYTEST_ARGS='-k 4096'"
	@echo "  make waves [T=rounder]       open newest .fst in GTKWave (layout: tb/waves/<T>.gtkw)"
	@echo "  make lint [TOP=fft]          verilator --lint-only over rtl/"
	@echo "  make py-lint / make fmt      ruff check / ruff format the Python"
	@echo "  make check                   lint + py-lint + test-model + test"
	@echo ""
	@echo "Vivado (out-of-context, reg-to-reg timing at PERIOD=$(PERIOD) ns)"
	@echo "  make synth TOP=fft GENERICS='N=4096'"
	@echo "  make impl  TOP=fft GENERICS='N=4096'     (+ place & route)"
	@echo "  make wns [MODS='power narrow:FRAC_I=30,FRAC_F=15'] [IMPL=1] [JOBS=2]   WNS table per module"
	@echo "  make wns MODS=power NOTE='registered the sum'    same, and log it for the README table + graph"
	@echo "       PART=$(PART) CLK=$(CLK) VIVADO=$(VIVADO)"
	@echo ""
	@echo "Tools"
	@echo "  $(PY) -m tools.plot_spectrum a.npy b.npy --fs 12000 --strings -o build/spec.png"
	@echo "  $(PY) -m tools.bitexact expected.hex got.hex --width 32 --fields 16,16"
	@echo ""
	@echo "  make clean                   delete build/"

venv: .venv/.installed
.venv/.installed: requirements.txt
	python3 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -r requirements.txt
	@touch $@

# pytest exits 5 when it collects no tests: treat that as "nothing yet", not failure.
test-model: .venv/.installed
	@$(PY) -m pytest model $(PYTEST_ARGS) || { rc=$$?; [ $$rc -eq 5 ] && echo "(no model tests yet)" || exit $$rc; }

# regenerate the ROM contents in rtl/rom/ from the Python model
mem: .venv/.installed
	@$(PY) -m tools.gen_mem

test: .venv/.installed
	@$(PY) -m pytest $(if $(T),tb/test_$(T).py,tb) $(PYTEST_ARGS) || { rc=$$?; [ $$rc -eq 5 ] && echo "(no RTL tests yet)" || exit $$rc; }

lint:
ifeq ($(strip $(RTL)),)
	@echo "(no RTL in rtl/ yet)"
else
	verilator --lint-only $(LINT_FLAGS) -Irtl $(if $(TOP),--top-module $(TOP),-Wno-MULTITOP) $(RTL)
endif

# Open the newest .fst (for T=<block> if given) in GTKWave, detached from the shell.
# If tb/waves/<T>.gtkw exists it's loaded, so a saved signal layout comes back each time.
waves:
	@f=$$(find build/sim -name '*.fst' $(if $(T),-path '*/$(T)*') -printf '%T@ %p\n' 2>/dev/null \
	      | sort -nr | head -1 | cut -d' ' -f2-); \
	test -n "$$f" || { echo "no waves yet: run  make test T=<block> WAVES=1"; exit 2; }; \
	sav="tb/waves/$(T).gtkw"; \
	if [ -n "$(T)" ] && [ -f "$$sav" ]; then args="-a $$sav"; else args=""; fi; \
	echo "opening $$f $${args:+(layout $$sav)}"; \
	nohup $(GTKWAVE) $$args "$$f" >/dev/null 2>&1 &

py-lint: .venv/.installed
	$(PY) -m ruff check $(PYSRC)

fmt: .venv/.installed
	$(PY) -m ruff format $(PYSRC)
	$(PY) -m ruff check --fix $(PYSRC)

check: lint py-lint test-model test

define vivado_run
	@test -n "$(TOP)" || { echo "set TOP=<module>"; exit 2; }
	@command -v $(VIVADO) >/dev/null || { echo "'$(VIVADO)' not found: source Vivado's settings64.sh or pass VIVADO=/path/to/vivado"; exit 2; }
	@mkdir -p $(VIV_OUT)
	cd $(VIV_OUT) && $(VIVADO) -mode batch -nojournal -log vivado.log \
	  -notrace -source $(CURDIR)/vivado/build.tcl \
	  -tclargs $(TOP) $(PART) $(CLK) $(PERIOD) $(CURDIR)/$(VIV_OUT) $(1) $(GENERICS)
	@grep -q '^result: PASS' $(VIV_OUT)/summary.txt
endef

# WNS table, one synthesis per module. MODS='power narrow:TOTAL_i=34,FRAC_I=30' picks modules
# and parameters, IMPL=1 adds place & route, JOBS is how many Vivados run at once.
# NOTE='what changed' logs the result to docs/timing.csv and updates the README table and graph.
wns: .venv/.installed
	@$(PY) -m tools.wns $(MODS) $(if $(filter 1,$(IMPL)),--impl) -j $(or $(JOBS),2) \
	  --part $(PART) --clk $(CLK) --period $(PERIOD)

# redraw the README table and graph from docs/timing.csv (after editing a note, say)
timing-report: .venv/.installed
	@$(PY) -m tools.timing_report

synth:
	$(call vivado_run,0)

impl:
	$(call vivado_run,1)

clean:
	rm -rf build .pytest_cache
	find . -name __pycache__ -not -path './.venv/*' -prune -exec rm -rf {} +
