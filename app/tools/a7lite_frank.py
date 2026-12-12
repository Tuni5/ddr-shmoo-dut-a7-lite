"""ddr-shmoo auf dem A7-Lite: Eingriffe fuer Datenraten jenseits der Spezifikation.

Wird von a7lite_build.py --frank importiert. LiteX und LiteDRAM bleiben unveraendert.
  1. DDR3-Latenzen ueber DDR3-1866 hinaus: CL14/CWL10 (JEDEC-Werte fuer DDR3-2133), weil
     LiteDRAM fuer DDR3 nur bis 1866 MT/s Latenzen kennt. CL14 ist das Maximum, das LiteDRAM
     programmieren kann.
  2. Ab 2400 MT/s: Auto-Precharge aus, MR0-WR auf 16 begrenzt (tWR passt nicht mehr in MR0).
Die PLL braucht hier keinen Eingriff: Das Ziel nimmt eine MMCM, deren VCO bis 2400 MT/s
(4 x Systemtakt = 1200 MHz) im Bereich fuer Speedgrade -1 bleibt. Ausserhalb der
Datenblattgrenzen sind trotzdem: MMCM-Ausgang und Taktnetz (1000 MHz), CPU-Logik und der
Speicher (MT41K256M16TW-107 ist ein DDR3-1866-Baustein).
Uebernommen aus frank_build.py des Arty-Projekts (02.12.2026).
"""
import sys

import litedram.common as ldc
import litedram.init as ldi
from litedram.core import controller as ldctrl

_orig_cl_cwl = ldc.get_default_cl_cwl


def _frank_cl_cwl(memtype, tck):
    try:
        return _orig_cl_cwl(memtype, tck)
    except ValueError:
        if memtype == "DDR3":
            print("### FRANKENSTEIN: DDR3 ueber 1866 MT/s, nehme CL14/CWL10 (DDR3-2133)")
            return 14, 10
        raise


ldc.get_default_cl_cwl = _frank_cl_cwl

_sys_clk = 100e6
if "--sys-clk-freq" in sys.argv:
    _sys_clk = float(sys.argv[sys.argv.index("--sys-clk-freq") + 1])
if _sys_clk >= 299e6:
    _orig_ctrl_init = ldctrl.ControllerSettings.__init__

    def _ctrl_init(self, *a, **kw):
        kw["with_auto_precharge"] = False
        _orig_ctrl_init(self, *a, **kw)

    ldctrl.ControllerSettings.__init__ = _ctrl_init
    _orig_round = ldi.round_up_to_mr_value

    def _round(value, table, name):
        try:
            return _orig_round(value, table, name)
        except ValueError:
            if name == "Write recovery":
                print("### FRANKENSTEIN: MR0-WR", value, "-> 16, Auto-Precharge aus")
                return max(table)
            raise

    ldi.round_up_to_mr_value = _round
