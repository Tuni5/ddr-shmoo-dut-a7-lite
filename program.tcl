# Laedt builds/bist_<rate>/gateware/microphase_a7_lite.bit ueber JTAG (fluechtig). Rate als Argument, Standard 800.
set rate 800
if {[llength $argv] > 0 && [lindex $argv 0] ne ""} { set rate [lindex $argv 0] }
set bit builds/bist_$rate/gateware/microphase_a7_lite.bit
if {![file exists $bit]} { puts "== Kein Bitstream: $bit =="; exit 1 }
open_hw_manager
connect_hw_server
if {[llength [get_hw_targets -quiet]] == 0} {
  puts "== KEIN JTAG-KABEL GEFUNDEN: USB-C an der Buchse JTAG pruefen =="
  close_hw_manager
  exit 2
}
open_hw_target
set d [lindex [get_hw_devices xc7a*] 0]
current_hw_device $d
set_property PROGRAM.FILE $bit $d
program_hw_devices $d
puts "== geladen: $bit =="
close_hw_manager
