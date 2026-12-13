"""ddr-shmoo host: serves the GUI and runs the sweeps. The host computes, the GUI only draws.

    python -m host.server            # then open http://127.0.0.1:8771
"""

from __future__ import annotations

import collections
import contextlib
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, runs
from .imports import NAME_RE, load_csv, build_facts, notes
from .sweep import Sweep
from .campaign import Campaign, builds as campaign_builds
from .target import open_target, SIM_RATES, SIM_ODT, SimTarget

app = FastAPI(title="ddr-shmoo")
RUNS_DIR: Path = config.RUNS_DIR


def runs_dir() -> Path:
    """Board runs in runs\\, simulator runs in runs\\sim\\. Show list, Shmoo and Compare use the
    folder of the current connection, so simulated numbers never stand next to measured ones."""
    return config.SIM_RUNS_DIR if isinstance(bench.target, SimTarget) else RUNS_DIR


class Bench:
    def __init__(self):
        self.target = None
        self.port = None
        self.lock = threading.Lock()
        self.sweep: Sweep | None = None
        self.campaign: Campaign | None = None
        self.log = collections.deque(maxlen=400)
        self.telemetry = {}
        self.build = None

    def say(self, msg: str) -> None:
        self.log.append({"t": time.strftime("%H:%M:%S"), "msg": msg})

    def busy(self) -> bool:
        return (self.sweep is not None and self.sweep.is_alive()) or \
               (self.campaign is not None and self.campaign.is_alive())


bench = Bench()


def _poll():
    while True:
        time.sleep(config.TELEMETRY_PERIOD_S)
        if bench.target is not None and not bench.busy():
            try:
                with bench.lock:
                    bench.telemetry = bench.target.telemetry()
            except Exception as e:                # link dead: drop it instead of repeating the error every second
                bench.telemetry = {}
                bench.say(f"link lost ({e}); disconnected. Restart 3_server.bat if this repeats.")
                with contextlib.suppress(Exception):
                    bench.target.close()
                bench.target, bench.port, bench.build = None, None, None
        elif bench.busy() and bench.sweep is not None and bench.sweep.steps:
            bench.telemetry = {**bench.telemetry, "temp_c": bench.sweep.steps[-1].get("temp_c")}


threading.Thread(target=_poll, daemon=True).start()


# ---- link ----------------------------------------------------------------------
class Connect(BaseModel):
    port: str = "SIM"


@app.post("/api/link/connect")
def connect(c: Connect):
    if bench.busy():
        raise HTTPException(409, "run active")
    if bench.target is not None:
        bench.target.close()
    try:
        bench.target = open_target(c.port)
    except Exception as e:
        bench.target = None
        bench.say(f"connect {c.port} failed: {e}")
        raise HTTPException(400, str(e))
    bench.port = c.port
    bench.build = bench.target.build()
    bench.telemetry = bench.target.telemetry()
    bench.say(f"connected {c.port} · {bench.build['ident']}")
    if bench.build.get("ident_ok") is False:
        bench.say("ident differs from csr.csv: wrong bitstream or wrong build folder")
    if bench.build.get("build_dir"):
        bench.say(f"build folder builds\\{bench.build['build_dir']}")
    if bench.build.get("boot_log"):
        bench.say(f"boot log {bench.build['boot_log']}")
    elif not bench.build.get("sim"):
        bench.say("no boot.log: trained taps unknown, run will not restore them")
    tr = bench.target.trained()
    bench.say("trained " + (", ".join(f"L{k} tap {v['tap']} bitslip {v['bitslip']}" for k, v in tr.items()) or "(unknown)"))
    return status()


@app.post("/api/link/disconnect")
def disconnect():
    if bench.busy():
        raise HTTPException(409, "run active")
    if bench.target is not None:
        bench.target.close()
        bench.say(f"disconnected {bench.port}")
    bench.target, bench.port, bench.build = None, None, None
    return status()


class SimBuild(BaseModel):
    rate_mts: int
    odt_fpga: int


@app.post("/api/sim/build")
def sim_build(b: SimBuild):
    """Stands in for loading another bitstream. Only for the simulator."""
    if not isinstance(bench.target, SimTarget):
        raise HTTPException(400, "not the simulator")
    if bench.busy():
        raise HTTPException(409, "run active")
    if b.rate_mts not in SIM_RATES or b.odt_fpga not in SIM_ODT:
        raise HTTPException(400, "no such sim build")
    bench.target.rate, bench.target.odt = b.rate_mts, b.odt_fpga
    bench.build = bench.target.build()
    bench.say(f"loaded {bench.build['bitstream']}")
    return status()


# ---- runs --------------------------------------------------------------------
class RunSettings(BaseModel):
    lanes: list[int] = Field(default_factory=lambda: list(config.LANES))
    taps: int = config.TAPS
    words: int = config.DEFAULT_WORDS
    pattern: str = "prbs"
    repeats: int = 1
    drive: int = 34
    seed: int = 1


@app.post("/api/run/start")
def run_start(s: RunSettings):
    if bench.target is None:
        raise HTTPException(400, "not connected")
    if bench.busy():
        raise HTTPException(409, "run active")
    if not s.lanes or any(l not in config.LANES for l in s.lanes):
        raise HTTPException(400, "lanes")
    if not (1 <= s.taps <= config.TAPS):
        raise HTTPException(400, "taps")
    if not (256 <= s.words <= config.MAX_WORDS):
        raise HTTPException(400, "words")
    if s.pattern not in config.PATTERNS or s.drive not in config.DRIVE_OHMS or not (1 <= s.repeats <= 100):
        raise HTTPException(400, "settings")
    bench.sweep = Sweep(bench.target, bench.lock, s.model_dump(), bench.say, runs_dir())
    bench.sweep.start()
    return status()


@app.post("/api/run/stop")
def run_stop():
    if bench.busy():
        bench.sweep.stop_flag.set()
    return status()


# ---- all rates in one go -------------------------------------------------------
class CampaignSettings(BaseModel):
    rates: list[str]
    mib: int = 64
    host: bool = True


def _campaign_builds() -> list[dict]:
    if isinstance(bench.target, SimTarget):          # the simulator's pretend builds
        return [{"key": str(r), "rate": r, "odt": bench.target.odt, "dir": "sim", "bit": True, "wns_ns": None,
                 "boot_log": False} for r in SIM_RATES]
    return campaign_builds()


@app.get("/api/campaign/builds")
def campaign_build_list():
    return _campaign_builds()


@app.post("/api/campaign/start")
def campaign_start(s: CampaignSettings):
    if bench.busy():
        raise HTTPException(409, "run active")
    have = {b["key"] for b in _campaign_builds()}
    rates = [r for r in s.rates if r in have]
    if not rates:
        raise HTTPException(400, "no rate selected")
    if not (1 <= s.mib <= 256):
        raise HTTPException(400, "MiB per tap: 1 to 256")
    bench.sweep = None
    bench.campaign = Campaign(bench, rates, {"mib": s.mib, "host": s.host})
    bench.campaign.start()
    return status()


@app.post("/api/campaign/stop")
def campaign_stop():
    if bench.campaign is not None and bench.campaign.is_alive():
        bench.campaign.stop_flag.set()
    return status()


@app.get("/api/runs")
def runs_list():
    return runs.list_runs(runs_dir())


class Archive(BaseModel):
    ids: list[str]


@app.post("/api/runs/archive")
def runs_archive(a: Archive):
    """Move runs to runs\\_archive\\ (or runs\\sim\\_archive\\). Nothing is deleted."""
    if bench.busy():
        raise HTTPException(409, "run active")
    d = runs_dir()
    moved = runs.archive(a.ids, d)
    if moved:
        bench.say(f"archived {len(moved)} run(s) to {d.name if d != RUNS_DIR else 'runs'}\\{config.ARCHIVE}")
    return {"moved": moved}


@app.get("/api/runs/{run_id}")
def run_get(run_id: str):
    if bench.sweep and bench.sweep.run_id == run_id and bench.sweep.header:
        return bench.sweep.view()
    for d in (runs_dir(), RUNS_DIR, config.SIM_RUNS_DIR):
        p = runs.run_path(run_id, d)
        if p is not None:
            return load_csv(p) if run_id.startswith("csv:") else runs.load(p)
    raise HTTPException(404, "no such run")


@app.get("/api/status")
def status():
    sw = bench.sweep
    run = {"state": "idle"}
    if sw is not None:
        run = {"state": sw.state if not sw.is_alive() else "running", "id": sw.run_id,
               "message": sw.message, "current": sw.current,
               "done": len(sw.steps), "total": len(sw.s["lanes"]) * sw.s["taps"]}
    return {
        "link": {"port": bench.port, "connected": bench.target is not None,
                 "sim": isinstance(bench.target, SimTarget)},
        "build": bench.build,
        "trained": bench.target.trained() if bench.target is not None else {},
        "board": bench.telemetry,
        "run": run,
        "campaign": bench.campaign.status() if bench.campaign is not None else {"state": "idle"},
        "log": list(bench.log)[-120:],
        "sim_builds": {"rates": SIM_RATES, "odt": SIM_ODT},
    }


@app.get("/api/rates")
def rates():
    """Facts per data rate for the Shmoo tab: build, Vivado timing, notes."""
    out = {}
    if config.BUILDS_DIR.exists():
        for d in list(config.BUILDS_DIR.glob("build_*")) + list(config.BUILDS_DIR.glob("bist_*")):
            parts = d.name.split("_")
            if len(parts) != 2 or not parts[1].isdigit():      # bist_800_odt50, bist_800_1210: not the rate's main build
                continue
            r = int(parts[1])
            out.setdefault(str(r), build_facts(r))
    for r, n in notes().items():
        out.setdefault(str(r), {})["note"] = n
    return {"spec_mts": config.SPEC_MTS, "rates": out}


@app.get("/")
def index():
    return FileResponse(config.UI_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8771, log_level="warning")
