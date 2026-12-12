# ddr-shmoo auf dem A7-Lite: Bitstream aus dem gerouteten Checkpoint schreiben, wenn der normale
# Build an einer DRC-Pruefung abbricht (Builds jenseits der Spezifikation).
# Stuft genau die Pruefungen zur Warnung herab, die als Error gemeldet werden, und nennt sie.
# Aufruf aus builds\bist_<rate>\gateware (macht 1_build.bat selbst).
open_checkpoint microphase_a7_lite_route.dcp
if {[catch { report_drc -ruledecks {bitstream_checks} -file frank_drc.rpt }]} {
  report_drc -file frank_drc.rpt
}
set ids {}
set f [open frank_drc.rpt r]
while {[gets $f line] >= 0} {
  if {[regexp {^([A-Z]+-[0-9]+)#[0-9]+ +Error} $line -> id] && [lsearch $ids $id] < 0} { lappend ids $id }
}
close $f
puts "### FRANKENSTEIN: DRC-Fehler herabgestuft: $ids"
foreach id $ids { set_property SEVERITY {Warning} [get_drc_checks $id] }
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
write_bitstream -force microphase_a7_lite.bit
quit
