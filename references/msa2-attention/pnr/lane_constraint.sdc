# Sub-block SDC for hardened msa2_mac_lane macro (target 500 MHz / 2000 ps)
current_design msa2_mac_lane

set clk_period [expr {[info exists ::env(CLK_PS)] ? $::env(CLK_PS) : 2000}]
set clk_port [get_ports clk]
create_clock -name core_clock -period $clk_period $clk_port

# All lane inputs are registered at top-level or SRAM outputs (~250 ps external launch+wire)
set non_clk_in [lsearch -inline -all -not -exact [all_inputs] $clk_port]
set_input_delay  [expr {min(250.0, $clk_period * 0.15)}] -clock core_clock $non_clk_in
set_output_delay [expr {min(350.0, $clk_period * 0.20)}] -clock core_clock [all_outputs]

set_false_path -from [get_ports rst_n]
