# ==============================================================================
# KV260 完整端到端硬件工程：Zynq UltraScale+ PS + 128-bit AXI-DMA + msa2_kv260_top
#
# 用法：
#   vivado -mode batch -source harness/fpga/tcl/build_msa2_kv260_bd.tcl \
#     -tclargs <rtl_dir> <out_dir> <board_repo_dir> [clk_mhz=150] [jobs=8] [skip_impl=0]
# ==============================================================================

if {$argc < 3} {
    puts "ERROR: 用法: -tclargs <rtl_dir> <out_dir> <board_repo_dir> [clk_mhz] [jobs] [skip_impl]"
    exit 1
}

set rtl_dir        [file normalize [lindex $argv 0]]
set out_dir        [file normalize [lindex $argv 1]]
set board_repo_dir [file normalize [lindex $argv 2]]
set clk_mhz        [expr {$argc >= 4 ? [lindex $argv 3] : 150}]
set jobs           [expr {$argc >= 5 ? [lindex $argv 4] : 8}]
set skip_impl      [expr {$argc >= 6 ? [lindex $argv 5] : 0}]

set proj_name      "msa2_kv260"
set proj_dir       [file join $out_dir "vivado_proj"]
set deploy_dir     [file join $out_dir "deploy"]
set script_dir     [file dirname [file normalize [info script]]]
set fpga_rtl_dir   [file normalize [file join $script_dir ".." "rtl"]]
set common_xdc     [file normalize [file join $script_dir ".." "constraints" "kv260_common.xdc"]]

file mkdir $out_dir
file mkdir $deploy_dir

if {[file isdirectory $board_repo_dir]} {
    set cur_repos [get_param board.repoPaths]
    if {[lsearch -exact $cur_repos $board_repo_dir] < 0} {
        lappend cur_repos $board_repo_dir
        set_param board.repoPaths $cur_repos
    }
}

puts "== Creating KV260 MSA2 Project in $proj_dir (clk=${clk_mhz} MHz, jobs=${jobs}) =="
create_project -force $proj_name $proj_dir -part xck26-sfvc784-2LV-c

set kv_boards [get_board_parts -quiet *kv260_som*]
if {[llength $kv_boards] > 0} {
    set chosen_board [lindex [lsort -decreasing $kv_boards] 0]
    puts "  Selected board_part: $chosen_board"
    set_property board_part $chosen_board [current_project]
}

# 添加业务 RTL 与 KV260 适配壳源码，全局启用 TARGET_FPGA=1
set dut_sv [lsort [glob -nocomplain [file join $rtl_dir "*.sv"]]]
set dut_v  [lsort [glob -nocomplain [file join $rtl_dir "*.v"]]]
set shell_sv [file join $fpga_rtl_dir "msa2_kv260_shell.sv"]
set shell_v  [file join $fpga_rtl_dir "msa2_kv260_top.v"]

if {[llength $dut_sv] == 0} {
    puts "ERROR: 未在 $rtl_dir 中找到 *.sv 文件"
    exit 2
}

add_files -norecurse [concat $dut_sv $dut_v [list $shell_sv $shell_v]]
set_property verilog_define {TARGET_FPGA=1} [current_fileset]
update_compile_order -fileset sources_1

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

# 2. AXI DMA（128-bit Direct Register 模式，最大 64 MiB 单次传输）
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

# 3. 例化 RTL Module Reference：msa2_kv260_top
create_bd_cell -type module -reference msa2_kv260_top msa2_kv260_top_0

# 4. SmartConnect（DMA MM2S + S2MM -> PS S_AXI_HP0_FPD）
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:* axi_smc_hp0
set_property -dict [list CONFIG.NUM_SI {2}] [get_bd_cells axi_smc_hp0]

# 5. AXI-Lite 互联：PS M_AXI_HPM0_LPD -> axi_dma_0/S_AXI_LITE 与 msa2_kv260_top_0/s_axi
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

apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config { \
        Clk_master {/zynq_ultra_ps_e_0/pl_clk0} \
        Clk_slave {/zynq_ultra_ps_e_0/pl_clk0} \
        Clk_xbar {/zynq_ultra_ps_e_0/pl_clk0} \
        Master {/zynq_ultra_ps_e_0/M_AXI_HPM0_LPD} \
        Slave {/msa2_kv260_top_0/s_axi} \
        ddr_seg {Auto} \
        intc_ip {/ps8_0_axi_periph} \
        master_apm {0} \
    } [get_bd_intf_pins msa2_kv260_top_0/s_axi]

# 6. AXI-HP0 数据通路互联
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_MM2S] [get_bd_intf_pins axi_smc_hp0/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_S2MM] [get_bd_intf_pins axi_smc_hp0/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_smc_hp0/M00_AXI] [get_bd_intf_pins zynq_ultra_ps_e_0/S_AXI_HP0_FPD]

# 7. AXI4-Stream 数据通路：DMA MM2S -> msa2_kv260_top -> DMA S2MM
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S] [get_bd_intf_pins msa2_kv260_top_0/s_axis]
connect_bd_intf_net [get_bd_intf_pins msa2_kv260_top_0/m_axis] [get_bd_intf_pins axi_dma_0/S_AXIS_S2MM]

# 8. 时钟与复位互联
set rst_cell [lindex [get_bd_cells -filter {VLNV =~ *proc_sys_reset*}] 0]
connect_bd_net [get_bd_pins zynq_ultra_ps_e_0/pl_clk0] \
    [get_bd_pins zynq_ultra_ps_e_0/saxihp0_fpd_aclk] \
    [get_bd_pins axi_smc_hp0/aclk] \
    [get_bd_pins axi_dma_0/m_axi_mm2s_aclk] \
    [get_bd_pins axi_dma_0/m_axi_s2mm_aclk]

connect_bd_net [get_bd_pins ${rst_cell}/peripheral_aresetn] \
    [get_bd_pins axi_smc_hp0/aresetn]

assign_bd_address
validate_bd_design
save_bd_design

# 生成顶层 Wrapper（关闭 per-IP OOC 以便全局 TARGET_FPGA=1 与 AreaOptimized_high 对 DUT 生效）
set bd_file [get_files ${bd_name}.bd]
set_property synth_checkpoint_mode None $bd_file
make_wrapper -files $bd_file -top
set wrapper_file [file join $proj_dir "${proj_name}.gen" "sources_1" "bd" $bd_name "hdl" "${bd_name}_wrapper.v"]
if {![file isfile $wrapper_file]} {
    set wrapper_file [file join $proj_dir "${proj_name}.srcs" "sources_1" "bd" $bd_name "hdl" "${bd_name}_wrapper.v"]
}
add_files -norecurse $wrapper_file
set_property top ${bd_name}_wrapper [current_fileset]
update_compile_order -fileset sources_1

if {$skip_impl != 0} {
    puts "== skip_impl=1: MSA2 KV260 Block Design 校验通过 =="
    exit 0
}

# 综合 + 实现 + 生成 Bitstream（100 MHz + AreaOptimized_high + 保持层次对称避免 Lane 膨胀）
set_property STEPS.SYNTH_DESIGN.ARGS.DIRECTIVE AreaOptimized_high [get_runs synth_1]
set_property STEPS.SYNTH_DESIGN.ARGS.RESOURCE_SHARING on [get_runs synth_1]
set_property STEPS.SYNTH_DESIGN.ARGS.FLATTEN_HIERARCHY none [get_runs synth_1]
set_property STEPS.OPT_DESIGN.ARGS.DIRECTIVE ExploreArea [get_runs impl_1]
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

# 导出配对 .bit 与 .hwh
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

open_run impl_1
report_utilization -file [file join $out_dir "utilization.rpt"]
report_utilization -hierarchical -hierarchical_depth 3 -file [file join $out_dir "utilization_hier.rpt"]
report_timing_summary -delay_type min_max -report_unconstrained -max_paths 10 \
    -file [file join $out_dir "timing_summary.rpt"]
report_power -file [file join $out_dir "power.rpt"]

puts "== MSA2 KV260 Bitstream 构建完成 =="
puts "  PYNQ 部署目录: $deploy_dir"
puts "    - ${proj_name}.bit"
puts "    - ${proj_name}.hwh"
