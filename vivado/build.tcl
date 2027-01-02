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
file delete [file join $outdir summary.txt]  ;# never leave an old result behind if this run fails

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

# ROM contents for $readmemh: copy next to where Vivado runs
foreach f [glob -nocomplain -directory [file join $root rtl rom] -type f *] { file copy -force $f [pwd] }

# Clock constraint, generated so the period comes from the command line.
set xdc [file join $outdir clocks.xdc]
set fh [open $xdc w]
# Does the top module use a clock? (looks for the port name in its source, comments stripped)
set has_clk 1
foreach f $srcs {
    set sf [open $f]; set txt [read $sf]; close $sf
    regsub -all {//[^\n]*} $txt {} txt
    regsub -all {/\*.*?\*/} $txt {} txt
    if {[regexp "\\mmodule\\s+$top\\M(.*?)\\mendmodule\\M" $txt -> body]} {
        set has_clk [regexp "\\m$clk\\M" $body]
    }
}
if {$has_clk} {
    puts $fh "create_clock -name clk -period $period \[get_ports $clk\]"
} else {
    # Pure combinational block: time input -> output as if it sat between two registers.
    puts $fh "create_clock -name virt -period $period"
    puts $fh "set_input_delay 0 -clock virt \[all_inputs\]"
    puts $fh "set_output_delay 0 -clock virt \[all_outputs\]"
}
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
set worst "n/a"
set levels "n/a"
if {$wns ne "n/a"} {
    set worst  "[get_property STARTPOINT_PIN $path] -> [get_property ENDPOINT_PIN $path]"
    set levels [get_property LOGIC_LEVELS $path]
}
proc count {pat} { return [llength [get_cells -quiet -hierarchical -filter "IS_PRIMITIVE && REF_NAME =~ $pat"]] }
set area "LUT [count LUT*], FF [count FD*], DSP [count DSP48*], BRAM36 [count RAMB36*], BRAM18 [count RAMB18*]"
set target [format %.1f [expr {1000.0 / $period}]]

set summary [file join $outdir summary.txt]
set fh [open $summary w]
foreach line [list \
    "top:    $top ([join $generics { }])" \
    "part:   $part" \
    "stage:  $stage" \
    "target: $target MHz ($period ns)" \
    "WNS:    $wns ns" \
    "fmax:   ~$fmax MHz" \
    "paths:  [expr {$has_clk ? {register to register} : {input to output, no clock}}]" \
    "levels: $levels" \
    "worst:  $worst" \
    "area:   $area" ] {
    puts $fh $line
    puts $line
}
if {$wns eq "n/a"} {
    set verdict "NO TIMING PATHS (no logic between two registers, or it is all inside one DSP or BRAM)"
} elseif {$wns >= 0} {
    set verdict "PASS"
} else {
    set verdict "FAIL"
}
puts $fh "result: $verdict"
close $fh
puts "result: $verdict"
puts "reports in $outdir"
