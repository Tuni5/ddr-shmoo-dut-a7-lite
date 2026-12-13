"""Fixed numbers of the bench. Everything the GUI may change lives in the run settings."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # ...\ddr-shmoo-dut-a7-lite\app
RUNS_DIR = ROOT / "runs"
SIM_RUNS_DIR = RUNS_DIR / "sim"        # simulator runs, kept apart so they never mix into board results
ARCHIVE = "_archive"                   # "Archive" in the GUI moves runs into <runs dir>\_archive\
UI_DIR = ROOT / "ui"

# The LiteX build this host talks to. csr.csv must come from the same build as the bitstream.
BUILDS_DIR = ROOT.parent / "builds"              # one LiteX build per data rate: bist_800 ...
BUILD_DIR = BUILDS_DIR / "bist_800"
CSR_CSV = BUILD_DIR / "csr.csv"
# BIOS boot log with the read-leveling lines; first one found wins.
BOOT_LOGS = (ROOT / "boot.log", BUILD_DIR / "boot.log")

# Vivado for loading bitstreams from the app ("All rates"). Override with the environment variable VIVADO_BAT.
import os as _os
VIVADO_BAT = _os.environ.get("VIVADO_BAT", r"C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat")

# Notes per data rate shown in the Shmoo tab (memtest result etc.); edit freely.
RATE_NOTES = RUNS_DIR / "rate_notes.json"
SPEC_MTS = 800           # DS181: DDR3 with a 4:1 controller on Artix-7 -2; speed grade of this chip is unverified

# Board facts the bitstream cannot report.
BOARD = "A7-Lite 35T"
ODT_FPGA = 40            # IN_TERM=UNTUNED_SPLIT_40 in the stock platform file; change with the build

# Artix-7 / Spartan-7 IDELAYE2 with a 200 MHz IDELAYCTRL reference: 32 taps of 1/(32*2*200 MHz).
TAP_PS = 78.125
TAPS = 32

# DDR3 x16: two byte lanes.
LANES = (0, 1)

# Memory drive strength (MR1 ODS). 34 ohm is what the build's init writes (MR1 = 0x006).
DRIVE_OHMS = (34, 40)

# Words read back per tap.
DEFAULT_WORDS = 4096
MAX_WORDS = 65536

PATTERNS = ("prbs", "walk", "aa55")

# Board telemetry poll (XADC) while idle, seconds.
TELEMETRY_PERIOD_S = 1.0
