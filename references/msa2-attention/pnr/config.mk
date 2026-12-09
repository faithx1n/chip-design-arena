# ORFS Top-Level Hierarchical Config: msa2_attention (V3 P_H=4 + 2a + 4x hardened msa2_mac_lane + 13x FakeRAM)
export PLATFORM = asap7
export DESIGN_NAME = msa2_attention
export DESIGN_NICKNAME = msa2_attention

export VERILOG_FILES = /rtl/sram_sp_wrapper.sv /rtl/kv_dequant_unit.sv /rtl/msa2_luts.sv /rtl/msa2_bf16_pack.sv /rtl/msa2_ctrl_fsm.sv /rtl/msa2_mac_lane.sv /rtl/msa2_bfp_fold.sv /rtl/msa2_out_drain.sv /rtl/msa2_attention.sv
export SDC_FILE = /design/constraint.sdc

# Hierarchical block: hardened msa2_mac_lane macro (built into /work/results/asap7/msa2_attention_msa2_mac_lane/base/)
export BLOCKS = msa2_mac_lane
export SYNTH_BLACKBOXES = msa2_mac_lane

# 760 x 710.1 um die (539,676 um^2, smaller than V2's 547,452 um^2!)
export DIE_AREA  = 0 0 760.050 710.100
export CORE_AREA = 25.002 25.110 734.994 684.990

export PLACE_DENSITY = 0.45
export CELL_PAD_IN_SITES_GLOBAL_PLACEMENT = 1
export CELL_PAD_IN_SITES_DETAIL_PLACEMENT = 1
export TNS_END_PERCENT = 100
export HOLD_SLACK_MARGIN = 85

export SYNTH_ARGS = -noshare
export SYNTH_HIERARCHICAL = 1
export SYNTH_MINIMUM_KEEP_SIZE = 200

export MIN_ROUTING_LAYER = M2
export MAX_ROUTING_LAYER = M9
export PDN_TCL = /design/pdn_hier.tcl
export MACRO_ROWS_HALO_X = 2.0
export MACRO_ROWS_HALO_Y = 2.0

export LEC_CHECK = 0
export SKIP_ANTENNA_REPAIR = 1
export SKIP_ANTENNA_REPAIR_POST_DRT = 1
export SKIP_VT_SWAP = 1
export SKIP_CRIT_VT_SWAP = 1
export OPT_POST_GRT_WNS = 0

# Platform FakeRAM macros + explicit 17-macro placement (13 SRAM + 4 hardened lanes)
export ADDITIONAL_LEFS += \
  $(PLATFORM_DIR)/lef/fakeram_512x128.lef \
  $(PLATFORM_DIR)/lef/fakeram7_64x256.lef \
  $(PLATFORM_DIR)/lef/fakeram_2048x128.lef \
  $(PLATFORM_DIR)/lef/fakeram7_128x64.lef

export ADDITIONAL_LIBS += \
  $(PLATFORM_DIR)/lib/NLDM/fakeram_512x128.lib \
  $(PLATFORM_DIR)/lib/NLDM/fakeram7_64x256.lib \
  $(PLATFORM_DIR)/lib/NLDM/fakeram_2048x128.lib \
  $(PLATFORM_DIR)/lib/NLDM/fakeram7_128x64.lib

export MACRO_PLACEMENT_TCL = /design/macro_place_hier.tcl
