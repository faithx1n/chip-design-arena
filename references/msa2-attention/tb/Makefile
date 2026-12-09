SIM ?= verilator
TOPLEVEL_LANG ?= verilog
TOPLEVEL ?= msa2_attention
MODULE ?= tb_msa2
COMPILE_ARGS += --timing

ifeq ($(MSA2_TB_COV),1)
COMPILE_ARGS += --coverage-line --coverage-toggle --coverage-user
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
