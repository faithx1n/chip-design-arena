# ==============================================================================
# KV260 Day-1 无 RTL 依赖冒烟工程：Zynq UltraScale+ PS + AXI-DMA + AXIS FIFO Loopback
#
# 用途：在业务 RTL 尚未冻结或板子刚到货当天，一次性验证：
#   1. Vivado + KV260 Board Files + xck26-sfvc784-2LV-c 工具链完整可用
#   2. Bitstream (.bit) + Hardware Handoff (.hwh) 导出流程
#   3. PYNQ-KV260 Overlay 加载与 DDR <-> AXI-DMA <-> PL 128-bit 环回吞吐
#
# 用法：
#   vivado -mode batch -source harness/fpga/tcl/build_loopback_bd.tcl \
#     -tclargs <out_dir> <board_repo_dir> [clk_mhz=150] [jobs=8] [skip_impl=0]
# ==============================================================================

if {$argc < 2} {
    puts "ERROR: 用法: -tclargs <out_dir> <board_repo_dir> [clk_mhz] [jobs] [skip_impl]"
    exit 1
}

set out_dir        [file normalize [lindex $argv 0]]
set board_repo_dir [file normalize [lindex $argv 1]]
set clk_mhz        [expr {$argc >= 3 ? [lindex $argv 2] : 150}]
set jobs           [expr {$argc >= 4 ? [lindex $argv 3] : 8}]
set skip_impl      [expr {$argc >= 5 ? [lindex $argv 4] : 0}]

set proj_name      "kv260_dma_loopback"
set proj_dir       [file join $out_dir "vivado_proj"]
set deploy_dir     [file join $out_dir "deploy"]
set script_dir     [file dirname [file normalize [info script]]]
set common_xdc     [file normalize [file join $script_dir ".." "constraints" "kv260_common.xdc"]]

file mkdir $out_dir
file mkdir $deploy_dir

if {[file isdirectory $board_repo_dir]} {
    set cur_repos [get_param board.repoPaths]
    lappend cur_repos $board_repo_dir
    set_param board.repoPaths $cur_repos
}

puts "== Creating KV260 Loopback Project in $proj_dir (clk=${clk_mhz} MHz, jobs=${jobs}) =="
create_project -force $proj_name $proj_dir -part xck26-sfvc784-2LV-c

# 优先使用 kv260_som:1.4 board_part（如已安装），否则回退纯器件模式
set kv_boards [get_board_parts -quiet *kv260_som*]
if {[llength $kv_boards] > 0} {
    set chosen_board [lindex [lsort -decreasing $kv_boards] 0]
    puts "  Selected board_part: $chosen_board"
    set_property board_part $chosen_board [current_project]
} else {
    puts "WARNING: 未找到 kv260_som board_part，继续使用纯器件 xck26-sfvc784-2LV-c"
}

if {[file isfile $common_xdc]} {
    add_files -fileset constrs_1 -norecurse $common_xdc
}

# 创建 Block Design
set bd_name "design_1"
create_bd_design $bd_name

# 1. Zynq UltraScale+ MPSoC PS
create_bd_cell -type ip -vlnv xilinx.com:ip:zynq_ultra_ps_e:* zynq_ultra_ps_e_0
if {[llength $kv_boards] > 0} {
    apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e \
        -config {apply_board_preset "1"} [get_bd_cells zynq_ultra_ps_e_0]
}
set_property -dict [list \
    CONFIG.PSU__USE__M_AXI_GP0 {0} \
    CONFIG.PSU__USE__M_AXI_GP1 {0} \
    CONFIG.PSU__USE__M_AXI_GP2 {1} \
    CONFIG.PSU__USE__S_AXI_GP2 {1} \
    CONFIG.PSU__SAXIGP2__DATA_WIDTH {128} \
    CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ $clk_mhz \
] [get_bd_cells zynq_ultra_ps_e_0]

# 2. AXI DMA（Direct Register 模式，128-bit 数据通道，26-bit 长度寄存器最大 64 MiB）
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:* axi_dma_0
set_property -dict [list \
    CONFIG.c_include_sg {0} \
    CONFIG.c_sg_length_width {26} \
    CONFIG.c_m_axi_mm2s_data_width {128} \
    CONFIG.c_m_axis_mm2s_tdata_width {128} \
    CONFIG.c_mm2s_burst_size {64} \
    CONFIG.c_m_axi_s2mm_data_width {128} \
    CONFIG.c_s_axis_s2mm_tdata_width {128} \
    CONFIG.c_s2mm_burst_size {64} \
] [get_bd_cells axi_dma_0]

# 3. AXI4-Stream Data FIFO（128-bit 环回缓冲，深度 512，支持 Packet 模式透传 TLAST）
create_bd_cell -type ip -vlnv xilinx.com:ip:axis_data_fifo:* axis_data_fifo_0
set_property -dict [list \
    CONFIG.FIFO_DEPTH {512} \
    CONFIG.HAS_TLAST {1} \
    CONFIG.HAS_TKEEP {1} \
] [get_bd_cells axis_data_fifo_0]

# 4. SmartConnect（把 DMA MM2S + S2MM 汇聚到 PS S_AXI_HP0_FPD）
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:* axi_smc_hp0
set_property -dict [list CONFIG.NUM_SI {2}] [get_bd_cells axi_smc_hp0]

# 5. 自动连线：AXI-Lite 控制口（PS M_AXI_HPM0_LPD -> DMA S_AXI_LITE）
apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config { \
        Clk_master {/zynq_ultra_ps_e_0/pl_clk0} \
        Clk_slave {/zynq_ultra_ps_e_0/pl_clk0} \
        Clk_xbar {/zynq_ultra_ps_e_0/pl_clk0} \
        Master {/zynq_ultra_ps_e_0/M_AXI_HPM0_LPD} \
        Slave {/axi_dma_0/S_AXI_LITE} \
        ddr_seg {Auto} \
        intc_ip {New AXI Interconnect} \
        master_apm {0} \
    } [get_bd_intf_pins axi_dma_0/S_AXI_LITE]

# 6. 连线：DMA MM2S/S2MM -> SmartConnect -> PS S_AXI_HP0_FPD
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_MM2S] [get_bd_intf_pins axi_smc_hp0/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_S2MM] [get_bd_intf_pins axi_smc_hp0/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_smc_hp0/M00_AXI] [get_bd_intf_pins zynq_ultra_ps_e_0/S_AXI_HP0_FPD]

# 7. 连线：AXIS Loopback（DMA MM2S -> FIFO -> DMA S2MM）
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S] [get_bd_intf_pins axis_data_fifo_0/S_AXIS]
connect_bd_intf_net [get_bd_intf_pins axis_data_fifo_0/M_AXIS] [get_bd_intf_pins axi_dma_0/S_AXIS_S2MM]

# 8. 时钟与复位互联
set rst_cell [lindex [get_bd_cells -filter {VLNV =~ *proc_sys_reset*}] 0]
connect_bd_net [get_bd_pins zynq_ultra_ps_e_0/pl_clk0] \
    [get_bd_pins zynq_ultra_ps_e_0/saxihp0_fpd_aclk] \
    [get_bd_pins axi_smc_hp0/aclk] \
    [get_bd_pins axis_data_fifo_0/s_axis_aclk] \
    [get_bd_pins axi_dma_0/m_axi_mm2s_aclk] \
    [get_bd_pins axi_dma_0/m_axi_s2mm_aclk]

connect_bd_net [get_bd_pins ${rst_cell}/peripheral_aresetn] \
    [get_bd_pins axi_smc_hp0/aresetn] \
    [get_bd_pins axis_data_fifo_0/s_axis_aresetn]

assign_bd_address
validate_bd_design
save_bd_design

# 生成顶层 Wrapper
set bd_file [get_files ${bd_name}.bd]
make_wrapper -files $bd_file -top
set wrapper_file [file join $proj_dir "${proj_name}.gen" "sources_1" "bd" $bd_name "hdl" "${bd_name}_wrapper.v"]
if {![file isfile $wrapper_file]} {
    set wrapper_file [file join $proj_dir "${proj_name}.srcs" "sources_1" "bd" $bd_name "hdl" "${bd_name}_wrapper.v"]
}
add_files -norecurse $wrapper_file
set_property top ${bd_name}_wrapper [current_fileset]
update_compile_order -fileset sources_1

if {$skip_impl != 0} {
    puts "== skip_impl=1: Block Design 生成与校验完成，跳过综合/实现 =="
    exit 0
}

# 综合 + 实现 + 生成 Bitstream
launch_runs synth_1 -jobs $jobs
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] != "100%"} {
    puts "ERROR: synth_1 failed"
    exit 2
}

launch_runs impl_1 -to_step write_bitstream -jobs $jobs
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] != "100%"} {
    puts "ERROR: impl_1 failed"
    exit 3
}

# 导出 PYNQ 所需的 .bit 与 .hwh（同名配对）
set bit_src [file join $proj_dir "${proj_name}.runs" "impl_1" "${bd_name}_wrapper.bit"]
set hwh_candidates [glob -nocomplain \
    [file join $proj_dir "${proj_name}.gen" "sources_1" "bd" $bd_name "hw_handoff" "${bd_name}.hwh"] \
    [file join $proj_dir "${proj_name}.srcs" "sources_1" "bd" $bd_name "hw_handoff" "${bd_name}.hwh"] \
]

if {[file isfile $bit_src]} {
    file copy -force $bit_src [file join $deploy_dir "${proj_name}.bit"]
}
if {[llength $hwh_candidates] > 0} {
    file copy -force [lindex $hwh_candidates 0] [file join $deploy_dir "${proj_name}.hwh"]
}

# 输出综合后资源与实现后时序报告
open_run impl_1
report_utilization -file [file join $out_dir "utilization.rpt"]
report_timing_summary -delay_type min_max -report_unconstrained -max_paths 10 \
    -file [file join $out_dir "timing_summary.rpt"]

puts "== KV260 DMA Loopback 构建完成 =="
puts "  PYNQ 部署文件目录: $deploy_dir"
puts "    - ${proj_name}.bit"
puts "    - ${proj_name}.hwh"
