# MSA2 主分支注意力核时序约束（默认 2000 ps / 500 MHz，可用 CLK_PS 覆盖）
if {[info exists ::env(CLK_PS)] && $::env(CLK_PS) ne ""} {
  set clk_period $::env(CLK_PS)
} elseif {[info exists ::env(MSA2_CLK_PS)] && $::env(MSA2_CLK_PS) ne ""} {
  set clk_period $::env(MSA2_CLK_PS)
} else {
  set clk_period 2000
}
set clk_name core_clock
set clk_port_name clk
set clk_io_pct 0.2

set clk_port [get_ports $clk_port_name]
create_clock -name $clk_name -period $clk_period $clk_port

set non_clock_inputs [lsearch -inline -all -not -exact [all_inputs] $clk_port]
set_input_delay [expr {$clk_period * $clk_io_pct}] -clock $clk_name $non_clock_inputs
set_output_delay [expr {$clk_period * $clk_io_pct}] -clock $clk_name [all_outputs]

# 异步低有效复位设为 false path
set_false_path -from [get_ports rst_n]
