# ddr-shmoo-dut-a7-lite

DDR3 bring-up, and later the shmoo, on the MicroPhase A7-Lite 35T (XC7A35T-FGG484, MT41K256M16, 1.5 V).
Sister project to the Arty S7 work in [ddr-shmoo](https://github.com/Tuni5/ddr-shmoo), kept separate for now.

## Run it

| Step | File | What it does |
|---|---|---|
| 1 | `1_build.bat` | Vivado builds `builds\bist_800` (about 10 minutes) |
| 2 | `2_program.bat` | Loads the bitstream over JTAG (volatile) |
| 3 | `3_server.bat` | Starts the `litex_server` bridge on COM12 at 460800 baud (`3_server.bat COM7` for another port) |
| 4 | `4_term.bat` | BIOS console. Type `reboot` there |

## Build `builds\bist_800`

- LiteX target `microphase_a7_lite`, variant 35t, built through `app\tools\a7lite_build.py`: BIST, XADC, DNA, and the same false paths as on the Arty. Speed grade -1, because the part's real grade can't be verified.
- 100 MHz system clock = 800 MT/s, CL6/CWL5, SSTL15, INTERNAL_VREF 0.75 V, `crossover+uartbone`.
- Generated on 10 Dec 2026 with LiteX 9683f88, LiteDRAM 17c5b51, litex-boards 7e945c8, the same revisions as the Arty builds. To regenerate you need a LiteX install with those sources and a RISC-V GCC. The call is in the header of `a7lite_build.py`.

## Build `builds\bist_2000` (out of spec)

- 250 MHz system clock = 2000 MT/s, CL14/CWL10, generated with `a7lite_build.py --frank` (`app\tools\a7lite_frank.py`).
- MMCM: VCO 1000 MHz, outputs 1000 MHz. If Vivado stops at a DRC check, `1_build.bat` writes the bitstream from the routed checkpoint through `app\tools\a7lite_bit.tcl` and lists the downgraded checks in `vivado_bit.log`.
- Use `1_build.bat 2000`, `2_program.bat 2000`, `4_term.bat 2000`. No argument means 800.

## Status

- `bist_800`: ran on the board on 10 Dec 2026, memtest and BIST fine.
- `bist_2000`: ran on the board on 10 Dec 2026 as well, memtest and BIST fine. Notes per rate are in `app\runs\rate_notes.json`.
