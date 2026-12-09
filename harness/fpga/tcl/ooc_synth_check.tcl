# ==============================================================================
# 通用 KV260 (xck26-sfvc784-2LV-c) Out-of-Context (OOC) 综合与资源/时序核查脚本
#
# 特点：完全与具体业务 RTL 解耦！未来任意 RTL（v2/v3 或被测模型提交）冻结后，
# 均可通过传入 rtl_dir 与 top_module 在 3–5 分钟内获得 KV260 真实资源与初步时序报告。
#
# 用法：
#   vivado -mode batch -source harness/fpga/tcl/ooc_synth_check.tcl \
#     -tclargs <rtl_dir> <top_module> <out_dir> [clk_ns=5.0] [clk_port=clk] [jobs=8]
# ==============================================================================

if {$argc < 3} {
    puts "ERROR: 用法: -tclargs <rtl_dir> <top_module> <out_dir> [clk_ns] [clk_port] [jobs]"
    exit 1
}

set rtl_dir    [file normalize [lindex $argv 0]]
set top_module [lindex $argv 1]
set out_dir    [file normalize [lindex $argv 2]]
set clk_ns     [expr {$argc >= 4 ? [lindex $argv 3] : 5.0}]
set clk_port   [expr {$argc >= 5 ? [lindex $argv 4] : "clk"}]
set jobs       [expr {$argc >= 6 ? [lindex $argv 5] : 8}]

set part_name  "xck26-sfvc784-2LV-c"
file mkdir $out_dir
set_param general.maxThreads $jobs

set sv_files [lsort [glob -nocomplain [file join $rtl_dir "*.sv"]]]
set v_files  [lsort [glob -nocomplain [file join $rtl_dir "*.v"]]]

if {[llength $sv_files] == 0 && [llength $v_files] == 0} {
    puts "ERROR: 在 $rtl_dir 中未找到任何 *.sv 或 *.v 文件"
    exit 2
}

puts "== KV260 OOC Synth Check =="
puts "  part       : $part_name"
puts "  rtl_dir    : $rtl_dir (sv=[llength $sv_files], v=[llength $v_files])"
puts "  top_module : $top_module"
puts "  clk_target : ${clk_ns} ns on port '${clk_port}'"

if {[llength $sv_files] > 0} {
    read_verilog -sv $sv_files
}
if {[llength $v_files] > 0} {
    read_verilog $v_files
}

# 生成临时 OOC 时钟约束
set ooc_xdc [file join $out_dir "ooc_clock.xdc"]
set fh [open $ooc_xdc w]
puts $fh "create_clock -period $clk_ns -name ooc_clk \[get_ports $clk_port\]"
close $fh
read_xdc -mode out_of_context $ooc_xdc

# 启用 TARGET_FPGA 宏，触发 sram_sp_wrapper 推断 BRAM36 / URAM288
synth_design \
    -top $top_module \
    -part $part_name \
    -mode out_of_context \
    -verilog_define TARGET_FPGA=1 \
    -flatten_hierarchy rebuilt

report_utilization -file [file join $out_dir "utilization.rpt"]
report_utilization -hierarchical -hierarchical_depth 3 -file [file join $out_dir "utilization_hier.rpt"]
report_timing_summary -delay_type min_max -report_unconstrained -max_paths 10 \
    -file [file join $out_dir "timing_summary.rpt"]
report_drc -file [file join $out_dir "drc_synth.rpt"]

write_checkpoint -force [file join $out_dir "${top_module}_ooc_synth.dcp"]
puts "== KV260 OOC Synth Check 完成，报告位于: $out_dir =="
