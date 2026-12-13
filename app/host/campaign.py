"""All rates in one go.

For every selected build folder builds\\bist_<rate>:
    1. load the bitstream over JTAG (Vivado batch, program.tcl in the project folder)
    2. read the BIOS output from the crossover UART, store it as builds\\bist_<rate>\\boot.log
    3. BIST memory test at the trained taps (tools\\bist.py)
    4. BIST scan under load, CSV into runs\\ (shows up in the Shmoo tab as "BIST")
    5. host scan like the Run button (JSONL into runs\\)
One summary per campaign in runs\\campaign_<stamp>.json, one line per rate in runs\\rate_notes.json.

Needs litex_server running (3_server.bat) and the JTAG cable. Nothing is connected while a
bitstream loads; the bridge itself survives the reload.

Connected to SIM, the campaign steps the simulator through its rates instead: host scan only,
no bitstream, no BIST, nothing written to rate_notes.json. The runs are marked "sim" as always.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from . import config
from .imports import build_facts, load_csv
from .sweep import Sweep

BUILD_RE = re.compile(r"^bist_((\d{3,4})(?:_odt(\d{2}))?)$")      # key = "800" or "800_odt50"
BITSTREAM = "microphase_a7_lite.bit"
PROMPT = "litex>"


def builds() -> list[dict]:
    """Build folders the campaign can use, slowest first."""
    out = []
    if config.BUILDS_DIR.exists():
        for d in config.BUILDS_DIR.iterdir():
            m = BUILD_RE.match(d.name)
            if not m or not (d / "csr.csv").is_file():
                continue
            key, rate, odt = m.group(1), int(m.group(2)), int(m.group(3) or config.ODT_FPGA)
            f = build_facts(key)
            out.append({"key": key, "rate": rate, "odt": odt, "dir": d.name,
                        "bit": (d / "gateware" / BITSTREAM).is_file(),
                        "wns_ns": f.get("wns_ns"), "boot_log": (d / "boot.log").is_file()})
    return sorted(out, key=lambda b: (b["rate"], b["odt"]))


def _bist_tool():
    spec = importlib.util.spec_from_file_location("bist_tool", config.ROOT / "tools" / "bist.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def program(key: str, timeout_s: float = 300) -> tuple[bool, str]:
    """Load builds\\bist_<key> over JTAG. Returns (ok, last lines of the Vivado output)."""
    root = config.ROOT.parent
    cmd = ["cmd", "/c", config.VIVADO_BAT, "-mode", "batch", "-nojournal", "-notrace",
           "-source", "program.tcl", "-log", str(Path("builds") / "program.log"), "-tclargs", str(key)]
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return False, f"Vivado did not finish within {timeout_s:.0f} s"
    except OSError as e:
        return False, str(e)
    text = (p.stdout or "") + (p.stderr or "")
    tail = " | ".join(l.strip() for l in text.splitlines() if l.strip().startswith(("==", "ERROR")))[-300:]
    return "== geladen" in text, tail or f"exit code {p.returncode}"


def capture_boot(csr_csv: Path, reset: bool, timeout_s: float, stop: threading.Event) -> str:
    """Drain the BIOS output from the crossover UART until the prompt. Empty string: CPU silent."""
    from litex import RemoteClient
    bus = RemoteClient(csr_csv=str(csr_csv))
    bus.open()
    try:
        r = bus.regs
        if reset:
            r.ctrl_reset.write(1)
            time.sleep(1.0)
        buf: list[str] = []
        t0 = last = time.time()
        while time.time() - t0 < timeout_s and not stop.is_set():
            if not r.uart_xover_rxempty.read():
                buf.append(chr(r.uart_xover_rxtx.read() & 0xFF))
                last = time.time()
                continue
            quiet = time.time() - last
            if PROMPT in "".join(buf[-40:]) and quiet > 0.6:
                break
            if not buf and quiet > 12:               # nothing at all: CPU does not run
                break
            time.sleep(0.01)
        return "".join(buf)
    finally:
        bus.close()


class Campaign(threading.Thread):
    def __init__(self, bench, rates: list[str], opts: dict):
        super().__init__(daemon=True)
        self.bench, self.rates, self.opts = bench, list(rates), opts
        self.stop_flag = threading.Event()
        self.state, self.message = "running", ""
        self.rate, self.phase = None, ""
        self.results: list[dict] = []
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        self.sim = bool(getattr(bench.target, "name", "") == "SIM")

    # ---- helpers ----------------------------------------------------------------
    def say(self, msg: str) -> None:
        self.bench.say(msg)

    def status(self) -> dict:
        return {"state": self.state if not self.is_alive() else "running", "message": self.message,
                "rate": self.rate, "phase": self.phase, "done": len(self.results),
                "total": len(self.rates), "results": self.results, "stamp": self.stamp}

    def _phase(self, phase: str) -> None:
        if self.stop_flag.is_set():
            raise _Stopped()
        self.phase = phase

    def _save(self) -> None:
        if self.sim:
            return
        out = config.RUNS_DIR / f"campaign_{self.stamp}.json"
        out.write_text(json.dumps({"stamp": self.stamp, "board": config.BOARD, "options": self.opts,
                                   "results": self.results}, indent=1), encoding="utf-8")
        try:
            notes = json.loads(config.RATE_NOTES.read_text(encoding="utf-8"))
        except Exception:
            notes = {}
        for r in self.results:                  # a rate that was never measured keeps its old note
            if r.get("note") not in ("no bitstream", "load failed"):
                notes[str(r.get("key", r["rate"]))] = r["note"]
        config.RATE_NOTES.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---- one rate -----------------------------------------------------------------
    def _one(self, key: str) -> dict:
        from .target.litex import LitexTarget, trained_from_log
        m = BUILD_RE.match(f"bist_{key}")
        rate, odt = int(m.group(2)), int(m.group(3) or config.ODT_FPGA)
        d = config.BUILDS_DIR / f"bist_{key}"
        res = {"rate": rate, "key": key, "odt": odt, "build": d.name, "time": time.strftime("%H:%M:%S"),
               "wns_ns": build_facts(key).get("wns_ns")}
        tag = f"{rate} MT/s" + (f" ODT {odt}" if odt != config.ODT_FPGA else "")
        parts: list[str] = []
        res["note"] = "not measured"
        if not (d / "gateware" / BITSTREAM).is_file():
            res["note"] = "no bitstream"
            self.say(f"{tag}: no bitstream in builds\\{d.name}, skipped")
            return res

        self._phase("load bitstream")
        self.say(f"{tag}: loading builds\\{d.name}")
        ok, tail = program(key)
        res["programmed"] = ok
        if not ok:
            res["note"] = "load failed"
            self.say(f"{tag}: load failed: {tail}")
            if "KEIN JTAG" in tail:                # no cable: every further rate would fail the same way
                self.say("no JTAG cable seen: campaign stopped (USB-C at the JTAG socket?)")
                raise _Stopped("no JTAG cable")
            return res
        time.sleep(1.5)

        self._phase("read BIOS output")
        # reading the UART through the bridge costs two register reads per character; the BIOS
        # output (about 4 kB with the memtest progress) takes about 40 s (12.12.2026, 700 MT/s)
        text = capture_boot(d / "csr.csv", reset=False, timeout_s=150, stop=self.stop_flag)
        if PROMPT not in text:
            self._phase("reset, read BIOS output")
            text = capture_boot(d / "csr.csv", reset=True, timeout_s=150, stop=self.stop_flag)
        text = re.sub(r"\x1b\[[0-9;]*m", "", text)            # BIOS colour codes
        booted = "Read leveling" in text or PROMPT in text
        res["boot"] = booted
        if text.strip():
            head = f"{config.BOARD}, builds\\{d.name}, read by the app on {time.strftime('%d.%m.%Y %H:%M:%S')}\n"
            (d / "boot.log").write_text(head + text.replace("\r", ""), encoding="utf-8")
        if not booted:
            res["note"] = "CPU silent" if not text.strip() else "BIOS did not reach the SDRAM init"
            self.say(f"{tag}: {res['note']}")
            return res
        trained = trained_from_log(text)
        res["trained"] = {k: {"tap": v["tap"], "bitslip": v["bitslip"]} for k, v in trained.items()}
        res["bios_memtest"] = "OK" if "Memtest OK" in text else ("KO" if "Memtest KO" in text else "?")
        parts.append(f"BIOS memtest {res['bios_memtest']}")
        self.say(f"{tag}: BIOS " + (", ".join(f"L{k} tap {v['tap']} b{v['bitslip']}" for k, v in res["trained"].items()) or "found no window")
                 + f" · memtest {res['bios_memtest']}")
        if len(trained) < 2:
            res["note"] = " · ".join(parts + ["no read window"])
            return res
        taps = f"{trained['0']['tap']},{trained['1']['tap']}"

        # --- BIST ---
        tool = _bist_tool()
        self._phase("BIST memory test")
        b = tool.Bist(str(d / "csr.csv"))
        try:
            x = b.xadc()
            if x and x.get("temp_c", -300) > -100 and x.get("vccint", 0) < 1.3:
                res["temp_c"], res["vccint"], res["vccaux"] = x["temp_c"], x["vccint"], x["vccaux"]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                tool.cmd_memtest(b, SimpleNamespace(restore=taps, bitslip=None, mib=64, loops=3))
            mt = out.getvalue()
            res["bist_memtest"] = "OK" if "BIST OK" in mt else ("hang" if "haengt" in mt else "errors")
            g = re.findall(r"lesen ([\d.]+) GB/s", mt)
            if g:
                res["read_gbps"] = float(g[-1])
            parts.append(f"BIST 3x64 MiB {res['bist_memtest']}")
            self.say(f"{tag}: BIST memtest {res['bist_memtest']}" + (f" · {g[-1]} GB/s" if g else ""))

            if res["bist_memtest"] != "hang":
                self._phase("BIST scan")
                csv_path = config.RUNS_DIR / time.strftime(f"bist_{key}_%Y%m%d-%H%M%S.csv")
                out = io.StringIO()
                try:
                    with contextlib.redirect_stdout(out):
                        tool.cmd_scan(b, SimpleNamespace(restore=taps, bitslip=None, mib=int(self.opts.get("mib", 64)),
                                                         out=str(csv_path)))
                except SystemExit:
                    self.say(f"{tag}: BIST scan aborted: {out.getvalue().strip().splitlines()[-1] if out.getvalue().strip() else ''}")
                if csv_path.exists():
                    v = load_csv(csv_path)
                    res["bist_csv"] = csv_path.name
                    res["bist_windows"] = {k: [l["window"]["first"], l["window"]["last"], l["window"]["taps"]]
                                           for k, l in v["lanes"].items()}
                    w = res["bist_windows"]
                    parts.append("load window " + " / ".join(f"{w[k][2]} taps" for k in sorted(w)))
                    self.say(f"{tag}: BIST scan " + ", ".join(
                        f"L{k} {w[k][0]}–{w[k][1]} ({w[k][2]} taps)" if w[k][2] else f"L{k} no clean tap" for k in sorted(w)))
        finally:
            b.close()

        # --- host scan, exactly the Run button ---
        if self.opts.get("host", True):
            self._phase("host scan")
            target = LitexTarget()
            self.bench.target, self.bench.port = target, "LITEX"
            self.bench.build = target.build()
            sw = Sweep(target, self.bench.lock, {"lanes": list(config.LANES), "taps": config.TAPS,
                                                 "words": config.DEFAULT_WORDS, "pattern": "prbs",
                                                 "repeats": 1, "drive": 34, "seed": 1},
                       self.bench.say, config.RUNS_DIR)
            sw.stop_flag = self.stop_flag
            self.bench.sweep = sw
            sw.run()                                   # in this thread
            res["host_run"] = sw.run_id
            view = sw.view()
            if view:
                res["host_windows"] = {k: [l["window"]["first"], l["window"]["last"], l["window"]["taps"]]
                                       for k, l in view["lanes"].items()}
            target.close()
            self.bench.target, self.bench.port, self.bench.build = None, None, None
        if "temp_c" in res:
            parts.append(f"{res['temp_c']:.0f} °C")
        if rate > 1866:
            parts.append("frank")
        if odt != config.ODT_FPGA:
            parts.insert(0, f"ODT {odt} Ω")
        res["note"] = " · ".join(parts)
        return res

    def _one_sim(self, key: str) -> dict:
        rate = int(str(key).split("_")[0])
        b = self.bench
        self._phase("host scan (sim)")
        b.target.rate = rate
        b.build = b.target.build()
        sw = Sweep(b.target, b.lock, {"lanes": list(config.LANES), "taps": config.TAPS,
                                      "words": config.DEFAULT_WORDS, "pattern": "prbs",
                                      "repeats": 1, "drive": 34, "seed": 1}, b.say, config.SIM_RUNS_DIR)
        sw.stop_flag = self.stop_flag
        b.sweep = sw
        sw.run()
        view = sw.view() or {"lanes": {}}
        w = {k: l["window"]["taps"] for k, l in view["lanes"].items()}
        return {"rate": rate, "key": str(key), "build": "sim", "time": time.strftime("%H:%M:%S"), "host_run": sw.run_id,
                "note": "sim · window " + " / ".join(f"{w[k]} taps" for k in sorted(w))}

    def run(self) -> None:
        b = self.bench
        try:
            if self.sim:
                self.say(f"campaign {self.stamp} (sim): {', '.join(str(r) for r in self.rates)} MT/s")
                for key in self.rates:
                    self.rate = key
                    self.results.append(self._one_sim(key))
                self.state = "done"
                return
            if b.target is not None:
                with contextlib.suppress(Exception):
                    b.target.close()
                b.target, b.port, b.build = None, None, None
            import socket
            try:
                socket.create_connection(("localhost", 1234), timeout=2).close()
            except OSError:
                raise _Stopped("litex_server not running: start 3_server.bat")
            self.say(f"campaign {self.stamp}: {', '.join(str(r) for r in self.rates)} MT/s")
            for key in self.rates:
                self.rate = str(key).replace("_odt", " ODT ")
                try:
                    res = self._one(str(key))
                except _Stopped:
                    raise
                except Exception as e:                # one rate failing must not end the campaign
                    res = {"rate": int(str(key).split("_")[0]), "key": str(key), "note": f"error: {e}",
                           "time": time.strftime("%H:%M:%S")}
                    self.say(f"{self.rate} MT/s: {res['note']}")
                    if b.target is not None:
                        with contextlib.suppress(Exception):
                            b.target.close()
                        b.target, b.port, b.build = None, None, None
                self.results.append(res)
                self._save()
            self.state = "done"
        except _Stopped as e:
            self.state, self.message = "stopped", str(e) or "stopped by user"
        except Exception as e:
            self.state, self.message = "error", str(e)
        finally:
            self.phase = ""
            with contextlib.suppress(Exception):
                self._save()
            self.say(f"campaign {self.stamp} {self.state}" + (f" ({self.message})" if self.message else "")
                     + f": {len(self.results)} of {len(self.rates)} rates")


class _Stopped(Exception):
    pass
