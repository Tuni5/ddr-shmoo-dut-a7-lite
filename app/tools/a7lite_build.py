"""ddr-shmoo: A7-Lite-Build mit LiteDRAM-BIST und XADC.

Gegenstueck zu shmoo_build.py fuer das MicroPhase A7-Lite 35T. Ruft das normale LiteX-Ziel
microphase_a7_lite auf, mit diesen Eingriffen zur Laufzeit (LiteX, LiteDRAM und das Ziel
selbst bleiben unveraendert):
  1. add_sdram(..., with_bist=True): Mustergenerator und -pruefer am DRAM-Port.
  2. XADC (S7SystemMonitor) und Device-DNA (S7DNA) ueber die Schalter des Ziels.
  3. Ident "ddr-shmoo on A7-Lite with BIST and XADC".
  4. False paths ab den statischen BIST-Konfigurationsregistern (wie beim Arty).
  6. Eigene PLL fuer die 200 MHz der IDELAYCTRL, damit die MMCM jede Rate im Raster trifft
     (ab den Builds vom 12.12.2026; bist_800 und bist_2000 vom 10.12. hatten nur die MMCM).
  5. Speedgrade -1 fuer PLL-Grenzen und Vivado-Timing: Auf dem FPGA dieses Boards sind
     Datumscode, Los und 2D-Code entfernt, der Speedgrade ist nicht belegbar (10.12.2026).
     Mit --sg 2 laesst sich fuer -2 bauen.

Aufruf aus einem leeren Build-Ordner, Argumente wie beim normalen Ziel:
  python3 .../app/tools/a7lite_build.py --variant 35t --sys-clk-freq 100e6 \\
      --uart-name crossover+uartbone --uart-baudrate 460800 --l2-size 0 \\
      --build --no-compile-gateware --output-dir . --csr-csv csr.csv  [--frank] [--sg 2] [--odt 50]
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

# 7. Eingangsabschluss des FPGA an DQ (Experiment 2): --odt 40 | 50 | 60. Das Ziel setzt
# IN_TERM=UNTUNED_SPLIT_40; ein anderer Wert steht im Ident ("ODT50"), damit App und csr.csv
# die Builds bei gleicher Rate auseinanderhalten.
ODT = 40
if "--odt" in sys.argv:
    i = sys.argv.index("--odt")
    ODT = int(sys.argv[i + 1])
    del sys.argv[i:i + 2]
assert ODT in (40, 50, 60), "ODT 40, 50 oder 60"
if ODT != 40:
    from litex.build.generic_platform import Misc  # noqa: E402
    from litex_boards.platforms import microphase_a7_lite as _pm  # noqa: E402
    for _io in _pm._io:
        if _io[0] == "ddram":
            for _s in _io[2:]:
                if getattr(_s, "name", "") == "dq":
                    _s.constraints = [Misc(f"IN_TERM=UNTUNED_SPLIT_{ODT}") if isinstance(c, Misc) and "IN_TERM" in c.misc else c
                                      for c in _s.constraints]
    IDENT += f" ODT{ODT}"
    print(f"### ddr-shmoo: IN_TERM=UNTUNED_SPLIT_{ODT} an DQ")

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

# 6. Takterzeugung mit eigener PLL fuer die 200 MHz der IDELAYCTRL.
# Das Ziel holt alle vier Takte aus einer MMCM. Dann muss der VCO ein Vielfaches von 200 MHz
# sein, und es bleiben nur 667, 800, 1000, 1200, 1600, 2000 und 2400 MT/s. Mit einer zweiten
# PLL fuer die 200 MHz ist die MMCM frei: VCO = 4 x Systemtakt (ab 1200 MT/s) oder
# 8 x Systemtakt (darunter), in 50-MHz-Schritten. Damit gehen 600 bis 1200 MT/s in 50er- und
# 1200 bis 2400 MT/s in 100er-Schritten exakt. Die Tap-Breite (78 ps) bleibt bei jeder Rate gleich.
from migen import ClockDomain, Signal  # noqa: E402
from litex.gen import LiteXModule  # noqa: E402
from litex.soc.cores.clock import S7MMCM, S7PLL, S7IDELAYCTRL  # noqa: E402


class _ShmooCRG(LiteXModule):
    def __init__(self, platform, sys_clk_freq, speedgrade=-2, with_dram=True):
        self.rst          = Signal()
        self.cd_sys       = ClockDomain()
        self.cd_sys4x     = ClockDomain()
        self.cd_sys4x_dqs = ClockDomain()
        self.cd_idelay    = ClockDomain()

        clk50 = platform.request("clk50")
        rst_n = platform.request("cpu_reset_n")

        self.pll = pll = S7MMCM(speedgrade=speedgrade)
        self.comb += pll.reset.eq(~rst_n | self.rst)
        pll.register_clkin(clk50, 50e6)
        pll.create_clkout(self.cd_sys,       sys_clk_freq,              margin=1e-3)
        platform.add_false_path_constraints(self.cd_sys.clk, pll.clkin)
        pll.create_clkout(self.cd_sys4x,     4*sys_clk_freq,            margin=1e-3)
        pll.create_clkout(self.cd_sys4x_dqs, 4*sys_clk_freq, phase=90,  margin=1e-3)

        self.pll_idelay = pll_idelay = S7PLL(speedgrade=speedgrade)
        self.comb += pll_idelay.reset.eq(~rst_n | self.rst)
        pll_idelay.register_clkin(clk50, 50e6)
        pll_idelay.create_clkout(self.cd_idelay, 200e6, margin=1e-3)

        self.idelayctrl = S7IDELAYCTRL(self.cd_idelay)
        print("### ddr-shmoo: MMCM fuer sys/sys4x, eigene PLL fuer 200 MHz (IDELAYCTRL)")


target._CRG = _ShmooCRG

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
