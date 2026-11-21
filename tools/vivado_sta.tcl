# vivado_sta.tcl <dcp> <timing.xdc> <outdir>: Vivado's timing of a json2dcp checkpoint.
# The XDC holds timing constraints only (clocks, clock groups); placement and pins are in the DCP.
set dcp [lindex $argv 0]; set xdc [lindex $argv 1]; set o [lindex $argv 2]
open_checkpoint $dcp
read_xdc -unmanaged $xdc
report_route_status -file $o/route_status.rpt
report_clocks -file $o/clocks.rpt
check_timing -file $o/check_timing.rpt
report_timing_summary -max_paths 5 -file $o/timing_summary.rpt
report_clock_interaction -file $o/clock_interaction.rpt
set f [open $o/route_status.rpt]; set t [read $f]; close $f
foreach l [split $t "\n"] { if {[regexp {# of (.*?)\.*\s*:\s*(\d+)} $l -> k v]} { puts "ROUTE [string trim $k] $v" } }
foreach c [get_clocks] {
  set s [get_timing_paths -quiet -group $c -setup -max_paths 1]; set h [get_timing_paths -quiet -group $c -hold -max_paths 1]
  puts "CLOCK $c period [get_property PERIOD $c] setup_slack [expr {$s eq {} ? {na} : [get_property SLACK $s]}] hold_slack [expr {$h eq {} ? {na} : [get_property SLACK $h]}]"
}
foreach {kind opt} {hold -hold setup -setup} {
  set ps [get_timing_paths -quiet $opt -max_paths 20000 -nworst 1 -unique_pins -slack_lesser_than 0]
  puts "[string toupper $kind]_VIOLATIONS [llength $ps]"
  set f [open $o/${kind}_violations.tsv w]
  puts $f "slack\tstartpoint\tendpoint\tlaunch_clock\tcapture_clock\tdatapath_delay"
  foreach p $ps { puts $f "[get_property SLACK $p]\t[get_property STARTPOINT_PIN $p]\t[get_property ENDPOINT_PIN $p]\t[get_property STARTPOINT_CLOCK $p]\t[get_property ENDPOINT_CLOCK $p]\t[get_property DATAPATH_DELAY $p]" }
  close $f
  report_timing $opt -max_paths 20 -nworst 1 -unique_pins -file $o/${kind}_worst.rpt
}
exit
