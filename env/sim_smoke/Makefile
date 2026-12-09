# cocotb + Verilator 冒烟测试（cocotb 2.x 变量名）
SIM ?= verilator
TOPLEVEL_LANG ?= verilog

PWD := $(shell pwd)
SIM_BUILD ?= $(HOME)/sim_smoke_build
RESULTS_FILE ?= $(HOME)/sim_smoke_results.xml

VERILOG_SOURCES += $(PWD)/dut.v
COCOTB_TOPLEVEL = dut
COCOTB_TEST_MODULES = test_dut

include $(shell cocotb-config --makefiles)/Makefile.sim
