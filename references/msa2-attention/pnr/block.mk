# ORFS Hierarchical Sub-Block Config: msa2_mac_lane (V3 P_H=4 + 2a single-buffer q_buf)
export PLATFORM = asap7
export DESIGN_NAME = msa2_mac_lane
export DESIGN_NICKNAME = msa2_attention_msa2_mac_lane

export VERILOG_FILES = /rtl/kv_dequant_unit.sv /rtl/msa2_luts.sv /rtl/msa2_mac_lane.sv
export SDC_FILE = /design/lane_constraint.sdc

# ~20,500 um^2 stdcell -> 46,427 um^2 core (~44.1% util, snapped to ASAP7 0.054x0.270 site grid)
export DIE_AREA  = 0 0 205.200 235.440
export CORE_AREA = 2.160 2.160 203.040 233.280

export PLACE_DENSITY = 0.52
export CELL_PAD_IN_SITES_GLOBAL_PLACEMENT = 1
export CELL_PAD_IN_SITES_DETAIL_PLACEMENT = 1
export TNS_END_PERCENT = 100

export SYNTH_ARGS = -noshare
export SYNTH_HIERARCHICAL = 1
export SYNTH_MINIMUM_KEEP_SIZE = 200

# Child uses M2..M5 so parent has M6..M9 completely open for PDN + top-level routing!
export MIN_ROUTING_LAYER = M2
export MAX_ROUTING_LAYER = M5
export PDN_TCL = $(PLATFORM_DIR)/openRoad/pdn/BLOCK_grid_strategy.tcl

# Keep abstract generation clean & fast
export LEC_CHECK = 0
export SKIP_ANTENNA_REPAIR = 1
export SKIP_ANTENNA_REPAIR_POST_DRT = 1
export SKIP_VT_SWAP = 1
export SKIP_CRIT_VT_SWAP = 1
export OPT_POST_GRT_WNS = 0
export ABSTRACT_SOURCE = 6_final
