read_liberty $HOME/riscv-tools/nangate45/NangateOpenCellLibrary_typical.lib
set_cmd_units -time ns -capacitance fF
set_wire_load_mode top
set_wire_load_model -name 5K_hvratio_1_1
read_verilog sta.v
link_design ExeUnit_17
create_clock -name core_clk -period 4.0 [get_ports clock]
set_clock_uncertainty 0.05 [get_clocks core_clk]
set_clock_transition 0.05 [get_clocks core_clk]
set inputs {}
foreach p [all_inputs] {if {[get_full_name $p] ne "clock"} {lappend inputs $p}}
set_input_delay -max 0.1 -clock core_clk $inputs
set_output_delay -max 0.1 -clock core_clk [all_outputs]
set_input_transition 0.05 $inputs
set_load 5.0 [all_outputs]
set sta_crpr_enabled 0
foreach p [all_inputs] {if {[string match *cgen* [get_full_name $p]]} {set_case_analysis 0 $p}}
report_checks -path_delay max -digits 6 -format full_clock_expanded -no_line_splits > global.rpt
puts "TIMING_COMPLETE"
exit
