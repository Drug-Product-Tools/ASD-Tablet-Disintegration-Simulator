"""Runs one analysis of the app in its own process: ``python -m tabpore.app.worker RUN_FOLDER``.

Reads ``job.json``, writes the results into the run folder, the log to ``log.txt`` and its progress
(the analysis steps as they start and finish) to ``status.json``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
import traceback
from pathlib import Path

_START = re.compile(r"^(.+?) \.\.\.$")
_END = re.compile(r"^(.+?) done \(")


def write_json(path: Path, data: dict) -> None:
    """Write atomically, so a reader never sees half a file."""
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for i in range(50):   # Windows refuses to replace a file another process has open for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02 * (i + 1))
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Status:
    def __init__(self, folder: Path):
        self.path = folder / "status.json"
        self.data = read_json(self.path, {}) or {}

    def update(self, **kw) -> None:
        self.data.update(kw)
        self.data["updated"] = time.time()
        write_json(self.path, self.data)


class StepHandler(logging.Handler):
    """Turns the pipeline's ``<step> ...`` / ``<step> done (...)`` log lines into progress."""

    def __init__(self, status: Status):
        super().__init__(logging.INFO)
        self.status = status

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            steps = self.status.data.setdefault("steps", [])
            m = _START.match(msg)
            if m and record.levelno == logging.INFO:
                steps.append({"name": m.group(1), "start": record.created, "end": None})
                self.status.update()
                return
            m = _END.match(msg)
            if m:
                for s in reversed(steps):
                    if s["name"] == m.group(1) and s["end"] is None:
                        s["end"] = record.created
                        break
                self.status.update()
                return
            if record.levelno >= logging.WARNING:
                w = self.status.data.setdefault("warnings", [])
                if len(w) < 30 and msg not in w:
                    w.append(msg)
                    self.status.update()
            elif msg.startswith("Low-memory mode"):
                self.status.update(mode="low-memory (slabs)")
        except Exception:  # progress must never stop the analysis
            pass


def _headline(summary: dict) -> dict:
    p = summary.get("porosity") or {}
    net = summary.get("network") or {}
    ing = net.get("ingress") or {}
    th = summary.get("threshold") or {}
    return {
        "total_percent": p.get("total_percent"), "open_percent": p.get("open_percent"),
        "closed_percent": p.get("closed_percent"), "core_percent": p.get("core_percent"),
        "envelope_volume_mm3": (summary.get("tablet") or {}).get("envelope_volume_mm3"),
        "channel_length_mm": net.get("total_length_mm"), "t50_s": ing.get("t50_s"),
        "voxel_size_um": summary.get("voxel_size_um"), "runtime_s": summary.get("runtime_s"),
        "peak_memory_gb": (summary.get("memory") or {}).get("peak_gb"),
        "cnr": th.get("contrast_to_noise"),
    }


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    folder = Path(argv[0])
    job = read_json(folder / "job.json")
    status = Status(folder)
    status.update(state="running", started=time.time(), pid=os.getpid(), steps=[], warnings=[], error=None)
    log = logging.getLogger("tabpore")
    log.setLevel(logging.INFO)
    fh = logging.FileHandler(folder / "log.txt", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    log.addHandler(fh)
    log.addHandler(StepHandler(status))
    logging.getLogger("porespy").setLevel(logging.WARNING)
    try:
        from .. import __version__
        from ..config import Config
        from ..pipeline import run

        log.info("tabpore %s, analysis %s of %s", __version__, folder.name, job["input"]["path"])
        settings = dict(job.get("settings") or {})
        settings["viewer_data"] = True
        cfg = Config.from_dict(settings)
        res = run(job["input"]["path"], folder, cfg, sample=job.get("sample") or None, **(job["input"].get("load") or {}))
        summary = read_json(folder / "summary.json", {})
        status.update(state="done", finished=time.time(), result=_headline(summary),
                      warnings=list(dict.fromkeys((status.data.get("warnings") or []) + list(res.warnings)))[:30])
        log.info("Finished")
        return 0
    except BaseException as exc:  # noqa: BLE001 - report every failure, including Ctrl+C
        log.error("Analysis failed: %s", exc)
        with open(folder / "log.txt", "a", encoding="utf-8") as fh2:
            fh2.write(traceback.format_exc())
        status.update(state="failed", finished=time.time(), error=f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
