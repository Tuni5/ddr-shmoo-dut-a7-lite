"""ddr-shmoo: A7-Lite-Build mit LiteDRAM-BIST und XADC.

Gegenstueck zu shmoo_build.py fuer das MicroPhase A7-Lite 35T. Ruft das normale LiteX-Ziel
microphase_a7_lite auf, mit diesen Eingriffen zur Laufzeit (LiteX, LiteDRAM und das Ziel
selbst bleiben unveraendert):
  1. add_sdram(..., with_bist=True): Mustergenerator und -pruefer am DRAM-Port.
  2. XADC (S7SystemMonitor) und Device-DNA (S7DNA) ueber die Schalter des Ziels.
  3. Ident "ddr-shmoo on A7-Lite with BIST and XADC".
  4. False paths ab den statischen BIST-Konfigurationsregistern (wie beim Arty).
  5. Speedgrade -1 fuer PLL-Grenzen und Vivado-Timing: Auf dem FPGA dieses Boards sind
     Datumscode, Los und 2D-Code entfernt, der Speedgrade ist nicht belegbar (10.12.2026).
     Mit --sg 2 laesst sich fuer -2 bauen.

Aufruf aus einem leeren Build-Ordner, Argumente wie beim normalen Ziel:
  python3 .../app/tools/a7lite_build.py --variant 35t --sys-clk-freq 100e6 \\
      --uart-name crossover+uartbone --uart-baudrate 460800 --l2-size 0 \\
      --build --no-compile-gateware --output-dir . --csr-csv csr.csv  [--frank] [--sg 2]
"""
import functools
import sys

SG = 1
if "--sg" in sys.argv:
    i = sys.argv.index("--sg")
    SG = int(sys.argv[i + 1])
    del sys.argv[i:i + 2]
assert SG in (1, 2), "Speedgrade 1 oder 2"

if "--frank" in sys.argv:      # ab 1867 MT/s: Latenzen ausserhalb von LiteDRAMs Tabelle
    sys.argv.remove("--frank")
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import a7lite_frank  # noqa: E402,F401  (wendet die Eingriffe beim Import an)

from litex.soc.integration import soc as litex_soc  # noqa: E402

from litex_boards.platforms import microphase_a7_lite as platform_mod  # noqa: E402
from litex_boards.targets import microphase_a7_lite as target  # noqa: E402

IDENT = "ddr-shmoo on A7-Lite with BIST and XADC"

# 1. BIST
_orig_add_sdram = litex_soc.LiteXSoC.add_sdram


@functools.wraps(_orig_add_sdram)
def _add_sdram(self, *args, **kwargs):
    kwargs.setdefault("with_bist", True)
    print("### ddr-shmoo: add_sdram mit BIST")
    return _orig_add_sdram(self, *args, **kwargs)


litex_soc.LiteXSoC.add_sdram = _add_sdram

# 3. Ident (ersetzt beim Eintragen, nicht in SoCCore.__init__, siehe shmoo_build.py)
_orig_add_identifier = litex_soc.LiteXSoC.add_identifier


@functools.wraps(_orig_add_identifier)
def _add_identifier(self, name="identifier", identifier="LiteX SoC", **kwargs):
    if str(identifier).startswith("LiteX SoC on Microphase A7-Lite"):
        identifier = IDENT
    return _orig_add_identifier(self, name=name, identifier=identifier, **kwargs)


litex_soc.LiteXSoC.add_identifier = _add_identifier

# 5. Speedgrade im Bausteinnamen (das Ziel kennt nur -2)
_orig_platform_init = platform_mod.Platform.__init__


@functools.wraps(_orig_platform_init)
def _platform_init(self, *args, **kwargs):
    _orig_platform_init(self, *args, **kwargs)
    # "xc7a35t-fgg484-2" -> "xc7a35tfgg484-1": Schreibweise wie in Vivado, Speedgrade ersetzt
    assert self.device.endswith("-2") and self.device.count("-") == 2, self.device
    self.device = self.device.replace("-", "", 1)[:-1] + str(SG)
    print("### ddr-shmoo: Baustein", self.device)


platform_mod.Platform.__init__ = _platform_init

# 2. und 4. XADC, DNA, Speedgrade der PLL, false paths
_orig_base_init = target.BaseSoC.__init__


@functools.wraps(_orig_base_init)
def _base_init(self, *args, **kwargs):
    kwargs["with_xadc"] = True
    kwargs["with_dna"] = True
    kwargs["speedgrade"] = -SG
    _orig_base_init(self, *args, **kwargs)
    print("### ddr-shmoo: XADC und DNA eingebaut, Speedgrade -%d" % SG)
    # XADC: LiteX teilt den Systemtakt fest durch 4 (INIT_42 = 0x0400). Der Wandlertakt darf
    # hoechstens 26 MHz haben; ueber 104 MHz Systemtakt (832 MT/s) liefert der XADC sonst Unsinn
    # (10.12.2026 bei 250 MHz: Temperatur 0, Spannungen 1,5 V). Teiler deshalb passend setzen.
    from migen.fhdl.specials import Instance
    from migen.fhdl.structure import Constant
    div = max(2, min(255, -(-int(self.sys_clk_freq) // int(26e6))))
    for sp in self.xadc._fragment.specials:
        if isinstance(sp, Instance) and sp.of == "XADC":
            for it in sp.items:
                if isinstance(it, Instance.Parameter) and it.name == "INIT_42":
                    it.value = Constant(div << 8)
                    print("### ddr-shmoo: XADC-Teiler %d, Wandlertakt %.1f MHz" % (div, self.sys_clk_freq / div / 1e6))
    for unit in ("generator", "checker"):
        for reg in ("base", "end", "length", "random"):
            self.platform.add_platform_command(
                "set_false_path -from [get_cells -hierarchical -filter {{NAME =~ sdram_%s_%s_storage_reg*}}]"
                % (unit, reg))
    print("### ddr-shmoo: BIST-Konfigurationsregister als false path")


target.BaseSoC.__init__ = _base_init

if __name__ == "__main__":
    target.main()
