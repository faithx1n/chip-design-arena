# Top-level SDC for hierarchical P_H=4 msa2_attention (500 MHz / 2000 ps)
current_design msa2_attention

set clk_period [expr {[info exists ::env(CLK_PS)] ? $::env(CLK_PS) : 2000}]
set clk_port [get_ports clk]
create_clock -name core_clock -period $clk_period $clk_port

set non_clk_in [lsearch -inline -all -not -exact [all_inputs] $clk_port]
set_input_delay  [expr {$clk_period * 0.2}] -clock core_clock $non_clk_in
set_output_delay [expr {$clk_period * 0.2}] -clock core_clock [all_outputs]

set_false_path -from [get_ports rst_n]
