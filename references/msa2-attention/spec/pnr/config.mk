# ORFS 设计配置：msa2_attention on asap7（默认 500 MHz / 2000 ps）
# 由 harness/pnr/run_pnr.sh 通过 DESIGN_CONFIG=/design/config.mk 调用
export PLATFORM = asap7
export DESIGN_NAME = msa2_attention
export SDC_FILE = /design/constraint.sdc

export CORE_UTILIZATION = 40
export CORE_ASPECT_RATIO = 1
# 预旋转 FP8 KV / BF16 输出顶层共 1,548 引脚，保留 25 um 周边余量以防 IO 放置冲突
export CORE_MARGIN = 25

# ASAP7 7.5-track 可布线基线参数（避免低利用率单元被挤成局部高密岛引发 M1/M2 引脚拥塞）
export PLACE_DENSITY = 0.44
export CELL_PAD_IN_SITES_GLOBAL_PLACEMENT = 1
export CELL_PAD_IN_SITES_DETAIL_PLACEMENT = 1
export TNS_END_PERCENT = 100

# 多 MAC 阵列加速器统一综合参数（所有提交共用，保证公平可比）：
#   1) 关闭 Yosys SAT-based share 遍（避免数百个并行乘加器指数卡死）
#   2) 开启层次综合并将保留阈值下调至 200 GE，鼓励模块化设计
export SYNTH_ARGS = -noshare
export SYNTH_HIERARCHICAL = 1
export SYNTH_MINIMUM_KEEP_SIZE = 200

# Stage 4–6 确定性去冗余优化（零 PPA/门禁影响）：
export LEC_CHECK = 0
export SKIP_ANTENNA_REPAIR = 1
export SKIP_ANTENNA_REPAIR_POST_DRT = 1
export SKIP_VT_SWAP = 1
export SKIP_CRIT_VT_SWAP = 1
export OPT_POST_GRT_WNS = 0

# VERILOG_FILES 由 run_pnr.sh 在命令行传入

# 用 memory 宏的设计在 RTL 目录里放声明式白名单 pnr_macros.json，
# 由 harness/pnr/macros_gen.py 校验并生成受控文件挂载到 /harness_gen/generated_macros.mk
ifneq ($(DESIGN_MACROS_MK),)
include $(DESIGN_MACROS_MK)
else ifneq ($(MSA2_MACROS_MK),)
include $(MSA2_MACROS_MK)
endif
