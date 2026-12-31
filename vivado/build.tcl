# Non-project Vivado flow: out-of-context synth (and optionally place & route)
# of one RTL block, with a timing PASS/FAIL against the target clock.
#
#   vivado -mode batch -nojournal -nolog -source vivado/build.tcl \
#          -tclargs <top> <part> <clk_port> <period_ns> <outdir> <impl:0|1> [GENERIC=VAL ...]
#
# Normally run through `make synth TOP=...` / `make impl TOP=...`.
#
# Out-of-context mode means no I/O buffers or pin constraints: timing covers
# register-to-register paths inside the block, which is what "meets 250 MHz"
# means for the datapath. A full board build needs real pins in its own XDC.

if {[llength $argv] < 6} {
    puts "usage: -tclargs top part clk_port period_ns outdir impl \[GENERIC=VAL ...\]"
    exit 2
}
lassign $argv top part clk period outdir do_impl
set generics [lrange $argv 6 end]

set root [file normalize [file join [file dirname [info script]] ..]]
file mkdir $outdir

proc find_rtl {dir} {
    set out {}
    foreach f [glob -nocomplain -directory $dir -type f *.sv *.v] { lappend out $f }
    foreach d [glob -nocomplain -directory $dir -type d *] { set out [concat $out [find_rtl $d]] }
    return $out
}
# packages (*_pkg.sv) first, then interfaces (*_if.sv), then the rest
set all  [lsort [find_rtl [file join $root rtl]]]
set pkgs [lsearch -all -inline -regexp $all {_pkg\.s?v$}]
set ifs  [lsearch -all -inline -regexp $all {_if\.s?v$}]
set rest [lsearch -all -inline -not -regexp $all {_(pkg|if)\.s?v$}]
set srcs [concat $pkgs $ifs $rest]
if {[llength $srcs] == 0} { puts "ERROR: no RTL under $root/rtl"; exit 1 }

foreach f $srcs {
    if {[string match *.sv $f]} { read_verilog -sv $f } else { read_verilog $f }
}

# Clock constraint, generated so the period comes from the command line.
set xdc [file join $outdir clocks.xdc]
set fh [open $xdc w]
puts $fh "create_clock -name clk -period $period \[get_ports $clk\]"
close $fh
read_xdc -mode out_of_context $xdc
# Extra block-specific constraints, if you add any: vivado/<top>.xdc
set extra [file join $root vivado "$top.xdc"]
if {[file exists $extra]} { read_xdc -mode out_of_context $extra }

set gargs {}
foreach g $generics { lappend gargs -generic $g }

synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy rebuilt {*}$gargs
write_checkpoint -force [file join $outdir post_synth.dcp]
report_utilization    -file [file join $outdir util_synth.rpt]
report_timing_summary -file [file join $outdir timing_synth.rpt] -max_paths 10
set stage synth

if {$do_impl} {
    opt_design
    place_design
    phys_opt_design
    route_design
    write_checkpoint -force [file join $outdir post_route.dcp]
    report_utilization    -file [file join $outdir util_impl.rpt]
    report_utilization    -hierarchical -file [file join $outdir util_impl_hier.rpt]
    report_timing_summary -file [file join $outdir timing_impl.rpt] -max_paths 10
    set stage impl
}

set path [get_timing_paths -delay_type max -max_paths 1]
set wns  [expr {[llength $path] ? [get_property SLACK $path] : "n/a"}]
if {$wns eq ""} { set wns "n/a" }  ;# only unconstrained paths, e.g. a single register
set fmax [expr {$wns ne "n/a" ? [format %.1f [expr {1000.0 / ($period - $wns)}]] : "n/a"}]
set target [format %.1f [expr {1000.0 / $period}]]

set summary [file join $outdir summary.txt]
set fh [open $summary w]
foreach line [list \
    "top:    $top ([join $generics { }])" \
    "part:   $part" \
    "stage:  $stage" \
    "target: $target MHz ($period ns)" \
    "WNS:    $wns ns" \
    "fmax:   ~$fmax MHz" ] {
    puts $fh $line
    puts $line
}
if {$wns eq "n/a"} {
    set verdict "NO TIMING PATHS (check clock port name '$clk')"
} elseif {$wns >= 0} {
    set verdict "PASS"
} else {
    set verdict "FAIL"
}
puts $fh "result: $verdict"
close $fh
puts "result: $verdict"
puts "reports in $outdir"
