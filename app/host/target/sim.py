"""Simulated board. Invented numbers, only for the GUI and the run logic.

The eye is a bit time minus a fixed closure, with Gaussian edges. The closure is set loosely to
what the A7-Lite showed on 10.12.2026 (about 270 ps missing per bit at 800 and at 2000 MT/s,
lane 1 a little narrower, drive strength without effect). The termination values are invented.
It is still a simulator: nothing here is a measurement.
"""

from __future__ import annotations

import math
import random
import time

from .. import config

# Builds the simulator can pretend to be: data rate (MT/s) and FPGA input termination (ohm).
SIM_RATES = (700, 800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400)   # the grid of the real builds
SIM_ODT = (40, 50, 60)


def _q(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2))


class SimTarget:
    name = "SIM"

    def __init__(self, rate_mts: int = 800, odt_fpga: int = 40, seed: int | None = None):
        self.rate = rate_mts
        self.odt = odt_fpga
        self.drive = 34
        self.rng = random.Random(seed)
        self.taps = {0: 0, 1: 0}
        self._trained = {0: {"tap": 20, "bitslip": 3}, 1: {"tap": 20, "bitslip": 3}}
        self._t0 = time.time()
        self._heat = 0.0                      # crude self-heating while a run is busy
        self.step_delay_s = 0.02              # makes a sim run take a few seconds

    # ---- build facts -------------------------------------------------------
    def build(self) -> dict:
        ui = 1e6 / self.rate
        return {
            "ident": f"ddr-shmoo sim · {config.BOARD} · {self.rate} MT/s · ODT {self.odt}",
            "board": config.BOARD,
            "sys_clk_mhz": round(self.rate / 8, 2),
            "rate_mts": self.rate,
            "ui_ps": round(ui, 1),
            "tap_ps": config.TAP_PS,
            "odt_fpga": self.odt,
            "bitstream": f"sim_{self.rate}_odt{self.odt}.bit",
            "sim": True,
        }

    def telemetry(self) -> dict:
        t = time.time() - self._t0
        temp = 41.2 + 0.4 * math.sin(t / 40) + self._heat + self.rng.gauss(0, 0.05)
        return {"temp_c": round(temp, 1),
                "vccint": round(1.000 + self.rng.gauss(0, 0.001), 3),
                "vccaux": round(1.801 + self.rng.gauss(0, 0.001), 3)}

    def trained(self) -> dict:
        return {str(k): dict(v) for k, v in self._trained.items()}

    # ---- knobs ---------------------------------------------------------------
    def set_drive(self, ohms: int) -> None:
        self.drive = ohms

    def set_tap(self, lanes: list[int], tap: int) -> None:
        for lane in lanes:
            self.taps[lane] = tap

    def restore(self) -> None:
        for lane, t in self._trained.items():
            self.taps[lane] = t["tap"]
        self._heat = 0.0

    def fill(self, pattern: str, words: int, seed: int) -> None:
        time.sleep(self.step_delay_s)

    # ---- the eye ---------------------------------------------------------------
    def _ber(self, lane: int, tap: int) -> float:
        ui = 1e6 / self.rate
        center_ps = (20.4 if lane == 0 else 20.1) * config.TAP_PS
        closure = 70.0                                    # set so the host-scan windows in whole taps match the A7-Lite
        closure += {34: 0, 40: 0}[self.drive]             # measured: no difference
        closure += {40: 0, 50: 10, 60: 25}[self.odt]      # invented
        closure += 35 if lane == 1 else 0
        sigma = 12.0
        left = center_ps - ui / 2 + closure / 2
        right = center_ps + ui / 2 - closure / 2
        p = tap * config.TAP_PS
        ber = _q((p - left) / sigma) + _q((right - p) / sigma)
        return min(0.5, ber)

    def check(self, lanes: list[int], pattern: str, words: int, seed: int) -> dict[int, tuple[int, int]]:
        time.sleep(self.step_delay_s)
        self._heat = min(1.5, self._heat + 0.01)
        return {lane: self._check1(lane, words) for lane in lanes}

    def _check1(self, lane: int, words: int) -> tuple[int, int]:
        bits = words * 16                    # 32-bit word, 16 bits of it are this lane
        ber = self._ber(lane, self.taps[lane])
        mean = ber * bits
        if mean > 50:
            errors = max(0, int(self.rng.gauss(mean, math.sqrt(mean))))
        else:                                # Poisson by inversion for the rare-error tails
            L, k, p = math.exp(-mean), 0, 1.0
            while True:
                p *= self.rng.random()
                if p <= L:
                    break
                k += 1
            errors = k
        return min(errors, bits), bits

    def close(self) -> None:
        pass
