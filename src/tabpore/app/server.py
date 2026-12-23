"""The tabpore app's web server.

``tabpore app`` starts it and opens the app in the default browser. It listens on 127.0.0.1 only,
so nothing leaves this computer. Each request must carry the session cookie that the start-up
address sets (the address holds a random key, kept in the workspace) and a Host header naming
this computer, so other web pages and other machines cannot use the app.

Scans are analysed one at a time, each in its own worker process (:mod:`tabpore.app.worker`);
results go to ``<workspace>/runs/<id>/``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from collections import deque
from datetime import datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .. import __version__
from .scan import SLICE_EXTS, VOLUME_EXTS, inspect_scan, read_calibration_slice, resolve_upload
from .worker import read_json, write_json

log = logging.getLogger("tabpore.app")

STATIC = Path(__file__).parent / "static"
COOKIE = "tabpore_session"
ACTIVE = ("queued", "running")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
ZIP_SKIP = {"viewer", "_work", "status.json", "worker.out", "external.json"}


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip()).strip("-.")
    return s[:48] or "scan"


def _safe_join(root: Path, rel: str) -> Path | None:
    """``root/rel`` if it stays inside ``root``; None for absolute paths, '..' or links out."""
    rel = rel.replace("\\", "/").lstrip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." or ":" in p for p in parts):
        return None
    p = root.joinpath(*parts)
    try:
        p.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return None
    return p


def default_workspace() -> Path:
    return Path(os.environ.get("TABPORE_WORKSPACE", Path.home() / "tabpore-app"))


# ----------------------------------------------------------------------------- runs and the queue

class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self.runs = self.root / "runs"
        self.uploads = self.root / "uploads"
        self.previews = self.root / ".previews"
        for d in (self.runs, self.uploads, self.previews):
            d.mkdir(parents=True, exist_ok=True)
        tok = self.root / ".session-key"
        if tok.is_file() and len(tok.read_text().strip()) >= 24:
            self.token = tok.read_text().strip()
        else:
            self.token = secrets.token_urlsafe(24)
            tok.write_text(self.token)
            try:
                os.chmod(tok, 0o600)
            except OSError:
                pass

    def run_dir(self, rid: str) -> Path | None:
        if not _ID.match(rid or ""):
            return None
        d = self.runs / rid
        return d if d.is_dir() else None

    def results_dir(self, rid: str) -> Path | None:
        """Where a run's results are: its own folder, or a results folder added with --open."""
        d = self.run_dir(rid)
        if d is None:
            return None
        ext = read_json(d / "external.json")
        return Path(ext["path"]) if ext and ext.get("path") else d

    def new_run_id(self, sample: str) -> str:
        base = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + _slug(sample)
        rid, k = base, 2
        while (self.runs / rid).exists():
            rid, k = f"{base}-{k}", k + 1
        return rid

    def run_info(self, rid: str, full: bool = False) -> dict | None:
        d = self.run_dir(rid)
        if d is None:
            return None
        job = read_json(d / "job.json", {}) or {}
        ext = read_json(d / "external.json")
        res = self.results_dir(rid)
        st = read_json(d / "status.json", {}) or {}
        if ext:
            st = {"state": "done" if (res / "summary.json").is_file() else "missing", "result": None}
        info = {"id": rid, "sample": job.get("sample") or rid, "created": job.get("created"),
                "input": (job.get("input") or {}).get("path"), "state": st.get("state", "unknown"),
                "result": st.get("result"), "error": st.get("error"), "external": bool(ext),
                "viewer": (res / "viewer" / "meta.json").is_file()}
        if ext and info["state"] == "done":
            from .worker import _headline

            info["result"] = _headline(read_json(res / "summary.json", {}) or {})
            info["sample"] = (read_json(res / "summary.json", {}) or {}).get("sample") or info["sample"]
        if full:
            info.update(job=job, status=st, log_tail=_tail(d / "log.txt", 40) if not ext else "",
                        files=_files(res) if info["state"] == "done" else [])
        return info


def _tail(path: Path, n: int) -> str:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 64_000))
            lines = fh.read().decode("utf-8", "replace").splitlines()
        return "\n".join(lines[-n:])
    except OSError:
        return ""


def _files(root: Path) -> list[dict]:
    out = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and rel.parts[0] not in ZIP_SKIP and not p.name.endswith(".tmp"):
            out.append({"path": rel.as_posix(), "bytes": p.stat().st_size})
    return out


class Jobs(threading.Thread):
    """Runs the queued analyses one after another, each in a worker process."""

    def __init__(self, ws: Workspace):
        super().__init__(daemon=True, name="tabpore-jobs")
        self.ws = ws
        self.queue: deque[str] = deque()
        self.cv = threading.Condition()
        self.current: tuple[str, subprocess.Popen] | None = None
        self.cancelled: set[str] = set()
        self.stopping = False
        # analyses that were running or queued when the app last stopped
        for d in ws.runs.iterdir():
            st = read_json(d / "status.json")
            if st and st.get("state") in ACTIVE:
                st.update(state="interrupted", error="The app was closed before this analysis finished.")
                write_json(d / "status.json", st)

    def submit(self, rid: str) -> None:
        with self.cv:
            self.queue.append(rid)
            self.cv.notify()

    def cancel(self, rid: str) -> bool:
        with self.cv:
            if rid in self.queue:
                self.queue.remove(rid)
                _set_state(self.ws.runs / rid, "cancelled")
                return True
            if self.current and self.current[0] == rid:
                self.cancelled.add(rid)
                _stop(self.current[1])
                return True
        return False

    def position(self, rid: str) -> int | None:
        with self.cv:
            return list(self.queue).index(rid) + 1 if rid in self.queue else None

    def shutdown(self) -> None:
        with self.cv:
            self.stopping = True
            for rid in list(self.queue):
                _set_state(self.ws.runs / rid, "interrupted", "The app was closed before this analysis started.")
            self.queue.clear()
            if self.current:
                self.cancelled.add(self.current[0])
                _stop(self.current[1])
            self.cv.notify()

    def is_active(self, rid: str) -> bool:
        with self.cv:
            return rid in self.queue or bool(self.current and self.current[0] == rid)

    def run(self) -> None:
        while True:
            with self.cv:
                while not self.queue and not self.stopping:
                    self.cv.wait()
                if self.stopping:
                    return
                rid = self.queue.popleft()
            try:
                self._run_one(rid)
            except Exception:  # noqa: BLE001 - one broken run must not stop the queue
                log.exception("Analysis %s could not be run", rid)
                with self.cv:
                    self.current = None

    def _run_one(self, rid: str) -> None:
        folder = self.ws.runs / rid
        if not (folder / "job.json").is_file():
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        with open(folder / "worker.out", "wb") as out:
            proc = subprocess.Popen([sys.executable, "-m", "tabpore.app.worker", str(folder)],
                                    stdout=out, stderr=subprocess.STDOUT, env=env, **kw)
            with self.cv:
                self.current = (rid, proc)
            code = proc.wait()
        with self.cv:
            self.current = None
            was_cancelled = rid in self.cancelled
            self.cancelled.discard(rid)
        if not folder.is_dir():
            return
        st = read_json(folder / "status.json", {}) or {}
        if was_cancelled:
            _set_state(folder, "interrupted" if self.stopping else "cancelled",
                       "The app was closed while this analysis ran." if self.stopping else None)
        elif st.get("state") not in ("done", "failed"):
            _set_state(folder, "failed", f"The analysis stopped unexpectedly (exit code {code}). "
                                         "If the computer ran out of memory, try low-memory mode.")
        shutil.rmtree(folder / "_work", ignore_errors=True)


def _stop(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            proc.terminate()
        else:
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                proc.kill()
            else:
                os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass


def _set_state(folder: Path, state: str, error: str | None = None) -> None:
    st = read_json(folder / "status.json", {}) or {}
    st.update(state=state, finished=time.time(), updated=time.time())
    if error is not None:
        st["error"] = error
    write_json(folder / "status.json", st)


# ----------------------------------------------------------------------------- HTTP

class AppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, ws: Workspace):
        super().__init__(addr, Handler)
        self.ws = ws
        self.jobs = Jobs(ws)
        self.jobs.start()
        self.uploads_lock = threading.Lock()


class HTTPError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class Handler(BaseHTTPRequestHandler):
    server: AppServer
    server_version = f"tabpore/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet: the terminal shows the app's own messages
        log.debug("%s %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------------ plumbing
    @property
    def ws(self) -> Workspace:
        return self.server.ws

    def _host_ok(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _authed(self) -> bool:
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie", ""))
        except Exception:
            return False
        m = c.get(COOKIE)
        return bool(m) and hmac.compare_digest(m.value, self.ws.token)

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False, default=str, allow_nan=False).encode(),
                   "application/json; charset=utf-8")

    def _file(self, path: Path, download: str | None = None) -> None:
        if not path.is_file():
            raise HTTPError(404, "Not found")
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json", "application/javascript"):
            ctype += "; charset=utf-8"
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        if download:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download)}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 1 << 20)

    def _body_json(self) -> dict:
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise HTTPError(415, "Send JSON")
        try:
            data = json.loads(self._raw or b"{}")
        except ValueError as exc:
            raise HTTPError(400, f"Bad JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise HTTPError(400, "Send a JSON object")
        return data

    def _denied(self) -> None:
        page = ("<!DOCTYPE html><meta charset=utf-8><title>tabpore</title>"
                "<body style='font:16px system-ui;margin:3em;max-width:40em'><h1>tabpore</h1>"
                "<p>Open the app with the address that <code>tabpore app</code> printed in its terminal window "
                "(it holds this computer's session key), or run <code>tabpore app</code> again.</p>")
        self._send(403, page.encode(), "text/html; charset=utf-8")

    def _dispatch(self, method: str) -> None:
        try:
            if not self._host_ok():
                self._send(421, b"This app only answers requests for 127.0.0.1 or localhost.", "text/plain")
                return
            url = urlsplit(self.path)
            q = parse_qs(url.query)
            path = unquote(url.path)
            if method == "GET" and path == "/" and "key" in q:   # the start-up address: set the cookie
                if hmac.compare_digest(q["key"][0], self.ws.token):
                    nxt = (q.get("next") or ["/"])[0]
                    nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/"
                    self.send_response(303)
                    self.send_header("Location", nxt)
                    self.send_header("Set-Cookie", f"{COOKIE}={self.ws.token}; Path=/; HttpOnly; SameSite=Strict; "
                                                   "Max-Age=31536000")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            if path == "/favicon.ico":
                self._file(STATIC / "favicon.svg")
                return
            if not self._authed():
                if method in ("POST", "PUT"):
                    self.close_connection = True
                self._denied()
                return
            self._raw = b""
            if method == "POST":   # read the whole (small) body now, so the connection stays in step
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1_000_000:
                    raise HTTPError(413, "Request too large")
                self._raw = self.rfile.read(n) if n else b""
            if method in ("POST", "PUT", "DELETE"):
                origin = self.headers.get("Origin")
                port = self.server.server_address[1]
                if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
                    raise HTTPError(403, "Cross-site request refused")
            for m, pattern, fn in ROUTES:
                if m == method:
                    hit = pattern.match(path)
                    if hit:
                        fn(self, q, *hit.groups())
                        return
            raise HTTPError(404, "Not found")
        except HTTPError as exc:
            if method in ("POST", "PUT"):
                self.close_connection = True   # the request body may be unread
            if self.path.startswith("/api/") or self.command != "GET":
                self._json({"error": exc.message}, exc.status)
            else:
                self._send(exc.status, exc.message.encode(), "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001
            log.exception("Request %s %s failed", method, self.path)
            try:
                self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            except Exception:
                pass

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    # ------------------------------------------------------------------ pages and files
    def page(self, q, name="index"):
        self._file(STATIC / f"{name}.html")

    def static(self, q, rel):
        p = _safe_join(STATIC, rel)
        if p is None:
            raise HTTPError(404, "Not found")
        self._file(p)

    def run_file(self, q, rid, rel):
        root = self.ws.results_dir(rid)
        p = _safe_join(root, rel) if root else None
        if p is None or (p.relative_to(root).parts[0] == "_work"):
            raise HTTPError(404, "Not found")
        self._file(p, download=p.name if "download" in q else None)

    def preview(self, q, key, axis):
        if not re.fullmatch(r"[0-9a-f]{20}", key):
            raise HTTPError(404, "Not found")
        self._file(self.ws.previews / key / f"{axis}.png")

    # ------------------------------------------------------------------ API
    def api_info(self, q):
        from ..config import Config
        from ..pipeline import _physical_memory_gb

        import importlib.util

        ram = _physical_memory_gb()
        defaults = Config().to_dict()
        plotly = importlib.util.find_spec("plotly") is not None
        defaults["html"] = defaults["html"] and plotly      # the stand-alone page needs plotly
        self._json({"version": __version__, "workspace": str(self.ws.root), "cores": os.cpu_count(),
                    "ram_gb": round(ram, 1) if ram else None, "defaults": defaults, "plotly": plotly,
                    "home": str(Path.home()), "running": self.server.jobs.current[0] if self.server.jobs.current else None,
                    "formats": sorted(SLICE_EXTS | VOLUME_EXTS)})

    def api_ingress_notes(self, q):
        from .. import ingress_notes

        self._json(ingress_notes.as_dict())

    def api_runs(self, q):
        runs = [self.ws.run_info(d.name) for d in sorted(self.ws.runs.iterdir(), reverse=True) if d.is_dir()]
        out = [r for r in runs if r]
        for r in out:
            if r["state"] == "queued":
                r["queue_position"] = self.server.jobs.position(r["id"])
        self._json({"runs": out})

    def api_run(self, q, rid):
        info = self.ws.run_info(rid, full=True)
        if info is None:
            raise HTTPError(404, "No such analysis")
        if info["state"] == "queued":
            info["queue_position"] = self.server.jobs.position(rid)
        info["active"] = self.server.jobs.is_active(rid)
        info["now"] = time.time()
        self._json(info)

    def api_log(self, q, rid):
        d = self.ws.run_dir(rid)
        if d is None:
            raise HTTPError(404, "No such analysis")
        self._file(d / "log.txt")

    def api_zip(self, q, rid):
        root = self.ws.results_dir(rid)
        if root is None:
            raise HTTPError(404, "No such analysis")
        info = self.ws.run_info(rid)
        tmp = self.ws.root / f".zip-{secrets.token_hex(6)}.zip"
        name = _slug(info["sample"]) + "-tabpore-results"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                for f in _files(root):
                    z.write(root / f["path"], f"{name}/{f['path']}")
                d = self.ws.run_dir(rid)
                for extra in ("job.json", "log.txt"):
                    if (d / extra).is_file() and not (root / extra).is_file():
                        z.write(d / extra, f"{name}/{extra}")
            self._file(tmp, download=name + ".zip")
        finally:
            tmp.unlink(missing_ok=True)

    def api_new_upload(self, q):
        uid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4)
        (self.ws.uploads / uid / "files").mkdir(parents=True)
        self._json({"id": uid})

    def api_put_file(self, q, uid):
        if not _ID.match(uid) or not (self.ws.uploads / uid / "files").is_dir():
            raise HTTPError(404, "No such upload")
        rel = (q.get("path") or [""])[0]
        dest = _safe_join(self.ws.uploads / uid / "files", rel)
        if dest is None:
            raise HTTPError(400, "Bad file name")
        n = self.headers.get("Content-Length")
        if n is None:
            raise HTTPError(411, "Content-Length needed")
        n = int(n)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        left = n
        with open(part, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left:
            part.unlink(missing_ok=True)
            raise HTTPError(400, "The upload was cut off")
        os.replace(part, dest)
        self._json({"ok": True, "bytes": n})

    def _input_path(self, data: dict) -> tuple[Path, str | None]:
        if data.get("upload"):
            uid = str(data["upload"])
            folder = self.ws.uploads / uid / "files"
            if not _ID.match(uid) or not folder.is_dir():
                raise HTTPError(404, "No such upload")
            try:
                return resolve_upload(folder), uid
            except ValueError as exc:
                raise HTTPError(400, str(exc)) from exc
        p = str(data.get("path") or "").strip().strip('"').strip("'")
        if not p:
            raise HTTPError(400, "Choose a scan, or give the path of a file or folder on this computer.")
        path = Path(p).expanduser()
        if not path.exists():
            raise HTTPError(400, f"Nothing found at {path}")
        return path.resolve(), None

    def api_inspect(self, q):
        data = self._body_json()
        path, uid = self._input_path(data)
        load = data.get("load") or {}
        try:
            info, previews = inspect_scan(path, load)
        except (ValueError, FileNotFoundError, OSError) as exc:
            msg = str(exc)
            need_raw = path.suffix.lower() in (".raw", ".vol", ".bin") and not load.get("raw_shape")
            raise HTTPError(400, "This raw volume needs its size and data type." if need_raw else msg) from exc
        key = hashlib.sha1((str(path) + json.dumps(load, sort_keys=True)).encode()).hexdigest()[:20]
        d = self.ws.previews / key
        d.mkdir(parents=True, exist_ok=True)
        for k, png in previews.items():
            (d / f"{k}.png").write_bytes(png)
        info["previews"] = {k: f"/api/previews/{key}/{k}.png" for k in previews}
        info["upload"] = uid
        info["raw"] = path.suffix.lower() in (".raw", ".vol", ".bin")
        self._json(info)

    def api_slice(self, q):
        data = self._body_json()
        path, _ = self._input_path(data)
        load = data.get("load") or {}
        z = int(data.get("z") or 0)
        max_px = max(64, min(320, int(data.get("max_px") or 224)))
        dr = data.get("display_range")
        dr_tuple = (float(dr[0]), float(dr[1])) if isinstance(dr, list) and len(dr) == 2 else None
        try:
            sl = read_calibration_slice(path, z, load=load, max_px=max_px, display_range=dr_tuple)
        except (ValueError, FileNotFoundError, OSError) as exc:
            raise HTTPError(400, str(exc)) from exc
        self._json(sl)

    def api_start(self, q):
        from ..config import Config

        data = self._body_json()
        path, uid = self._input_path(data.get("input") or {})
        sample = str(data.get("sample") or "").strip() or (path.name if path.is_dir() else path.stem)
        settings = dict(data.get("settings") or {})
        settings.pop("viewer_data", None)
        try:
            cfg = Config.from_dict(settings)
        except (ValueError, TypeError) as exc:
            raise HTTPError(400, f"Settings: {exc}") from exc
        if cfg.voxel_size_um is None:
            raise HTTPError(400, "Give the voxel size: lengths, the tablet outline and the water model need it.")
        rid = self.ws.new_run_id(sample)
        folder = self.ws.runs / rid
        folder.mkdir()
        load = {k: v for k, v in ((data.get("input") or {}).get("load") or {}).items() if v not in (None, "", [])}
        job = {"id": rid, "sample": sample, "created": datetime.now().isoformat(timespec="seconds"),
               "input": {"path": str(path), "upload": uid, "load": load}, "settings": settings,
               "app_version": __version__}
        write_json(folder / "job.json", job)
        write_json(folder / "status.json", {"state": "queued", "queued": time.time(), "steps": []})
        self.server.jobs.submit(rid)
        self._json({"id": rid}, 201)

    def api_cancel(self, q, rid):
        if self.ws.run_dir(rid) is None:
            raise HTTPError(404, "No such analysis")
        self._json({"cancelled": self.server.jobs.cancel(rid)})

    def api_delete(self, q, rid):
        d = self.ws.run_dir(rid)
        if d is None:
            raise HTTPError(404, "No such analysis")
        st = read_json(d / "status.json", {}) or {}
        if self.server.jobs.is_active(rid) or (st.get("state") in ACTIVE and not (d / "external.json").is_file()):
            raise HTTPError(409, "This analysis is still running or finishing: stop it, or wait a moment, then delete it.")
        job = read_json(d / "job.json", {}) or {}
        shutil.rmtree(d, ignore_errors=True)
        uid = (job.get("input") or {}).get("upload")
        if uid and _ID.match(uid):   # the uploaded copy goes when no other analysis uses it
            used = any(((read_json(o / "job.json", {}) or {}).get("input") or {}).get("upload") == uid
                       for o in self.ws.runs.iterdir())
            if not used:
                shutil.rmtree(self.ws.uploads / uid, ignore_errors=True)
        self._json({"deleted": rid})

    def api_browse(self, q):
        p = (q.get("path") or [""])[0].strip() or str(Path.home())
        path = Path(p).expanduser()
        if path.is_file():
            path = path.parent
        if not path.is_dir():
            raise HTTPError(400, f"Not a folder: {path}")
        path = path.resolve()
        entries = []
        try:
            items = sorted(path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except PermissionError as exc:
            raise HTTPError(403, f"This folder cannot be read: {path}") from exc
        n_slices, images = 0, []
        for x in items:
            if x.name.startswith("."):
                continue
            try:
                ext = x.suffix.lower()
                if x.is_dir():
                    entries.append({"name": x.name, "kind": "folder"})
                elif ext in (".tif", ".tiff") and x.stat().st_size >= 64_000_000:   # a stack, not one slice
                    entries.append({"name": x.name, "kind": "volume", "bytes": x.stat().st_size})
                elif ext in SLICE_EXTS:
                    n_slices += 1
                    if len(images) < 3:
                        images.append({"name": x.name, "kind": "image", "bytes": x.stat().st_size})
                elif ext in VOLUME_EXTS:
                    entries.append({"name": x.name, "kind": "volume", "bytes": x.stat().st_size})
            except OSError:
                continue
            if len(entries) > 2000:
                break
        if n_slices == 1 and images[0]["name"].lower().endswith((".tif", ".tiff")):
            images[0]["kind"] = "volume"     # one TIFF on its own: a multi-page stack
            n_slices = 0
        entries += images
        self._json({"path": str(path), "parent": str(path.parent) if path.parent != path else None,
                    "entries": entries, "n_images": n_slices,
                    "sep": os.sep, "roots": _roots()})


def _roots() -> list[str]:
    if os.name == "nt":
        return [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:\\").exists()]
    return ["/"]


R = re.compile
ROUTES = [
    ("GET", R(r"^/$"), lambda h, q: h.page(q, "index")),
    ("GET", R(r"^/view$"), lambda h, q: h.page(q, "view")),
    ("GET", R(r"^/static/(.+)$"), Handler.static),
    ("GET", R(r"^/runs/([^/]+)/(.+)$"), Handler.run_file),
    ("GET", R(r"^/api/previews/([^/]+)/(xy|xz|yz)\.png$"), Handler.preview),
    ("GET", R(r"^/api/info$"), Handler.api_info),
    ("GET", R(r"^/api/ingress-notes$"), Handler.api_ingress_notes),
    ("GET", R(r"^/api/runs$"), Handler.api_runs),
    ("GET", R(r"^/api/runs/([^/]+)$"), Handler.api_run),
    ("GET", R(r"^/api/runs/([^/]+)/log$"), Handler.api_log),
    ("GET", R(r"^/api/runs/([^/]+)/zip$"), Handler.api_zip),
    ("GET", R(r"^/api/browse$"), Handler.api_browse),
    ("POST", R(r"^/api/uploads$"), Handler.api_new_upload),
    ("PUT", R(r"^/api/uploads/([^/]+)$"), Handler.api_put_file),
    ("POST", R(r"^/api/inspect$"), Handler.api_inspect),
    ("POST", R(r"^/api/slice$"), Handler.api_slice),
    ("POST", R(r"^/api/runs$"), Handler.api_start),
    ("POST", R(r"^/api/runs/([^/]+)/cancel$"), Handler.api_cancel),
    ("POST", R(r"^/api/runs/([^/]+)/delete$"), Handler.api_delete),
]

try:
    from asd_disint.web import ROUTES as _ASD_ROUTES
    ROUTES.extend(_ASD_ROUTES)
except ImportError:
    pass


def add_results_folder(ws: Workspace, folder: Path) -> str:
    """Show a results folder made with ``tabpore run --viewer-data`` in the app, without copying it."""
    folder = Path(folder).expanduser().resolve()
    if not (folder / "summary.json").is_file():
        raise FileNotFoundError(f"No tabpore results (summary.json) in {folder}")
    for d in ws.runs.iterdir():
        ext = read_json(d / "external.json")
        if ext and Path(ext.get("path", "")) == folder:
            return d.name
    s = read_json(folder / "summary.json", {}) or {}
    rid = ws.new_run_id(s.get("sample") or folder.name)
    (ws.runs / rid).mkdir()
    write_json(ws.runs / rid / "external.json", {"path": str(folder)})
    write_json(ws.runs / rid / "job.json", {"id": rid, "sample": s.get("sample") or folder.name,
                                            "created": datetime.now().isoformat(timespec="seconds"),
                                            "input": {"path": (s.get("input") or {}).get("source")}})
    if not (folder / "viewer" / "meta.json").is_file():
        log.warning("%s has no viewer data: run `tabpore run ... --viewer-data` to see it in the viewer.", folder)
    return rid


def make_server(workspace: Path | None = None, port: int = 8765, tries: int = 20) -> AppServer:
    ws = Workspace(workspace or default_workspace())
    last = None
    for p in range(port, port + tries):
        try:
            return AppServer(("127.0.0.1", p), ws)
        except OSError as exc:
            last = exc
    raise OSError(f"No free port from {port} to {port + tries - 1}: {last}")


def serve(port: int = 8765, workspace: Path | None = None, open_browser: bool = True,
          open_run: Path | None = None) -> int:
    srv = make_server(workspace, port)
    ws = srv.ws
    start = "/"
    if open_run is not None:
        rid = add_results_folder(ws, open_run)
        start = f"/view?run={rid}"
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    url = f"{base}/?key={ws.token}" + (f"&next={quote(start)}" if start != "/" else "")
    print(f"tabpore {__version__} is running at {base}/", flush=True)
    print(f"  Open this address if no browser window appears:\n  {url}", flush=True)
    print(f"  Results are saved in {ws.root}", flush=True)
    print("  Keep this window open while you use the app; press Ctrl+C here to stop it.", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nStopping tabpore...", flush=True)
    finally:
        srv.jobs.shutdown()
        srv.server_close()
    return 0
