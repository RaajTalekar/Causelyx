"""Causelyx dashboard server (standard library only - nothing to install).

REST + Server-Sent Events:

  GET  /api/status                 environment: Ollama, installed models, pytest
  GET  /api/cases                  evaluation dataset (for the case picker)
  GET  /api/cases/<id>             files of one case
  POST /api/runs                   start a run            -> {id}
  GET  /api/runs/<id>/events       live event stream (SSE)
  GET  /api/runs/<id>              final report
  POST /api/runs/<id>/cancel
  POST /api/runs/<id>/apply        copy a verified patch into the original repo
  POST /api/localize               localization only (no model)
  POST /api/bench                  start a benchmark     -> {id}
  GET  /api/bench/<id>/events      live benchmark stream (SSE)
  GET  /api/bench/files            saved result files
  GET  /api/bench/file?name=...    one saved result
  GET  /api/ablation               localization ablation (no model)
"""
from __future__ import annotations

import atexit
import json
import mimetypes
import os
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..config import DEFAULT_HOST, DEFAULT_MODEL, Config
from ..llm.factory import make_backend
from ..llm.ollama import OllamaBackend
from ..localize.retriever import StaticAnalysisRetriever
from ..models import PatchRecord
from ..pipeline import Pipeline, sandbox_copy
from ..repair.applier import PatchApplier, PatchConflict
from ..report import to_markdown
from ..verify import VerificationModule

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluation import benchmark as bench_mod          # noqa: E402
from evaluation.dataset import case_files, load_cases  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


# --------------------------------------------------------------------------- #
# job handles
# --------------------------------------------------------------------------- #
class Job:
    def __init__(self, kind: str) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.kind = kind
        self.events: List[Dict] = []
        self.done = False
        self.cond = threading.Condition()
        self.cancel = threading.Event()
        self.report: Optional[Dict] = None
        self.meta: Dict = {}
        self.cleanup = None
        self.created = time.time()

    def push(self, ev: Dict) -> None:
        with self.cond:
            self.events.append(ev)
            self.cond.notify_all()

    def finish(self) -> None:
        with self.cond:
            self.done = True
            self.cond.notify_all()


JOBS: Dict[str, Job] = {}


def _cleanup_all() -> None:
    for job in list(JOBS.values()):
        if job.cleanup:
            try:
                job.cleanup()
            except Exception:       # noqa: BLE001
                pass


atexit.register(_cleanup_all)


def _config_from(body: Dict) -> Config:
    raw = dict(body.get("config") or {})
    cfg = Config.from_dict(raw)
    if cfg.backend == "baseline":
        cfg.model = "rule-based-mutation"
    return cfg


def _resolve_source(body: Dict):
    """Return (repo path to copy, bug report, label, case or None)."""
    if body.get("source") == "case":
        cases = {c.id: c for c in load_cases()}
        case = cases.get(body.get("case_id", ""))
        if not case:
            raise ValueError("Unknown case.")
        return case.repo, body.get("bug_report") or case.bug_report, case.id, case
    path = os.path.abspath(os.path.expanduser(body.get("path", "")))
    if not os.path.isdir(path):
        raise ValueError(f"Folder not found: {path}")
    return path, body.get("bug_report", ""), os.path.basename(path), None


# --------------------------------------------------------------------------- #
# job runners
# --------------------------------------------------------------------------- #
def start_run(body: Dict) -> Job:
    cfg = _config_from(body)
    src, bug, label, case = _resolve_source(body)
    job = Job("run")
    job.meta = {"label": label, "original": src, "case": case.id if case else None,
                "bug_report": bug}
    work, cleanup = sandbox_copy(src)
    job.cleanup = cleanup
    job.meta["sandbox"] = work
    JOBS[job.id] = job

    def target() -> None:
        try:
            pipe = Pipeline(cfg, on_event=job.push, cancel=job.cancel)
            rep = pipe.run(work, bug)
            job.report = rep.to_dict()
            if case is not None:
                faulty = case.faulty
                sel = rep.selected or {}
                job.report["ground_truth"] = {
                    "faulty": faulty,
                    "shortlist_hit": any(case.is_fault(u["file"], u["name"]) for u in rep.shortlist),
                    "fixed_unit_correct": bool(sel) and case.is_fault(sel.get("file", ""), sel.get("name", "")),
                }
        except Exception as exc:                          # noqa: BLE001
            job.push({"type": "fatal", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            job.finish()

    threading.Thread(target=target, daemon=True).start()
    return job


def start_bench(body: Dict) -> Job:
    cfg = _config_from(body)
    cases = load_cases(only=body.get("cases") or None)
    repeats = max(1, min(int(body.get("repeats", 1)), 10))
    job = Job("bench")
    job.meta = {"backend": cfg.backend, "model": cfg.model, "repeats": repeats}
    JOBS[job.id] = job

    def target() -> None:
        try:
            ok, msg = make_backend(cfg).available()
            if not ok:
                job.push({"type": "fatal", "message": msg})
                return
            job.push({"type": "bench_start", "cases": [c.brief() for c in cases], "repeats": repeats,
                      "total": len(cases) * repeats})
            data = bench_mod.run_benchmark(cases, cfg, repeats, job.push, job.cancel)
            data["ablation"] = bench_mod.localization_ablation(cases, cfg)
            path = bench_mod.save_result(data)
            job.report = data
            job.push({"type": "bench_done", "file": os.path.basename(path), "summary": data["summary"],
                      "ablation": data["ablation"]})
        except Exception as exc:                          # noqa: BLE001
            job.push({"type": "fatal", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            job.finish()

    threading.Thread(target=target, daemon=True).start()
    return job


def do_localize(body: Dict) -> Dict:
    cfg = _config_from(body)
    src, bug, _label, case = _resolve_source(body)
    work, cleanup = sandbox_copy(src)
    try:
        base = VerificationModule(work, cfg).run() if cfg.use_test_signal else None
        loc = StaticAnalysisRetriever(cfg).localize(work, bug, base)
        return {
            "keywords": loc.keywords, "units_total": loc.units_total, "files_total": loc.files_total,
            "repo_tokens_est": loc.repo_tokens_est,
            "units": [u.brief() for u in loc.all_units],
            "shortlist": [u.to_dict() for u in loc.shortlist], "fallback": loc.fallback,
            "empty_reason": loc.empty_reason,
            "signal": loc.signal.summary() if loc.signal else None,
            "baseline": base.to_dict() if base else None,
        }
    finally:
        cleanup()


def do_apply(job: Job) -> Dict:
    rep = job.report or {}
    if rep.get("status") != "verified" or not rep.get("patch"):
        raise ValueError("Only a verified fix can be applied.")
    if job.meta.get("case"):
        raise ValueError("Dataset cases are read-only demos. Run on your own repository to apply a fix.")
    p = rep["patch"]
    patch = PatchRecord(file=p["file"], original=p["original"], replacement=p["replacement"],
                        start=p["start"], end=p["end"], unit_uid=p.get("unit_uid", ""))
    applier = PatchApplier(job.meta["original"])
    try:
        applier.apply(patch)
        applier.discard()
    except PatchConflict as exc:
        applier.close()
        raise ValueError(str(exc)) from exc
    return {"applied": True, "file": p["file"], "path": job.meta["original"]}


def do_status(query: Dict) -> Dict:
    host = (query.get("host") or [DEFAULT_HOST])[0]
    model = (query.get("model") or [DEFAULT_MODEL])[0]
    cfg = Config(backend="ollama", host=host, model=model)
    ollama = {"reachable": False, "models": [], "model_ready": False, "message": ""}
    be = OllamaBackend(cfg)
    try:
        ollama["models"] = be.installed_models()
        ollama["reachable"] = True
    except Exception:                                      # noqa: BLE001
        pass
    ok, msg = be.available()
    ollama["model_ready"], ollama["message"] = ok, msg
    import importlib.util
    return {"version": __version__, "ollama": ollama, "default_model": DEFAULT_MODEL,
            "default_host": DEFAULT_HOST,
            "pytest": importlib.util.find_spec("pytest") is not None,
            "python": sys.version.split()[0], "cases": len(load_cases())}


_ABLATION_CACHE: Dict = {}


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Causelyx/" + __version__

    def log_message(self, fmt, *args) -> None:             # quiet
        pass

    # -- helpers -------------------------------------------------------------------
    def _json(self, data, code: int = 200) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> Dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _static(self, rel: str) -> None:
        rel = rel.lstrip("/") or "index.html"
        full = os.path.realpath(os.path.join(STATIC, rel))
        if not full.startswith(os.path.realpath(STATIC)) or not os.path.isfile(full):
            return self._json({"error": "not found"}, 404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as fh:
            raw = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def _sse(self, job: Job) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        sent = 0
        try:
            while True:
                with job.cond:
                    while sent >= len(job.events) and not job.done:
                        if not job.cond.wait(timeout=15):
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                    batch = job.events[sent:]
                    sent = len(job.events)
                    finished = job.done and sent >= len(job.events)
                for ev in batch:
                    self.wfile.write(b"data: " + json.dumps(ev).encode("utf-8") + b"\n\n")
                self.wfile.flush()
                if finished:
                    self.wfile.write(b"event: end\ndata: {}\n\n")
                    self.wfile.flush()
                    return
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # -- routing ----------------------------------------------------------------------------
    def do_GET(self) -> None:                               # noqa: N802
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        try:
            if path == "/api/status":
                return self._json(do_status(q))
            if path == "/api/cases":
                return self._json([c.brief() for c in load_cases()])
            if path.startswith("/api/cases/"):
                cid = path.rsplit("/", 1)[1]
                case = next((c for c in load_cases() if c.id == cid), None)
                if not case:
                    return self._json({"error": "unknown case"}, 404)
                return self._json({**case.brief(), "files": case_files(case), "faulty": case.faulty,
                                   "source_files": case.source_files})
            m = path.split("/")
            if path.startswith("/api/runs/") and len(m) == 5 and m[4] == "events":
                job = JOBS.get(m[3])
                return self._sse(job) if job else self._json({"error": "unknown run"}, 404)
            if path.startswith("/api/bench/") and len(m) == 5 and m[4] == "events":
                job = JOBS.get(m[3])
                return self._sse(job) if job else self._json({"error": "unknown benchmark"}, 404)
            if path.startswith("/api/runs/") and len(m) == 4:
                job = JOBS.get(m[3])
                if not job:
                    return self._json({"error": "unknown run"}, 404)
                if q.get("format", [""])[0] == "markdown" and job.report:
                    from ..models import RunReport  # noqa: F401
                    return self._json({"markdown": _markdown_from_dict(job.report)})
                return self._json({"done": job.done, "report": job.report, "meta": job.meta})
            if path == "/api/bench/files":
                return self._json(_list_results())
            if path == "/api/bench/file":
                return self._json(_read_result(q.get("name", [""])[0]))
            if path == "/api/ablation":
                if "ab" not in _ABLATION_CACHE:
                    _ABLATION_CACHE["ab"] = bench_mod.localization_ablation(load_cases(), Config(backend="baseline"))
                return self._json(_ABLATION_CACHE["ab"])
            return self._static(path)
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:                            # noqa: BLE001
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self) -> None:                              # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/runs":
                return self._json({"id": start_run(body).id})
            if path == "/api/bench":
                return self._json({"id": start_bench(body).id})
            if path == "/api/localize":
                return self._json(do_localize(body))
            parts = path.split("/")
            if path.startswith("/api/runs/") and len(parts) == 5:
                job = JOBS.get(parts[3])
                if not job:
                    return self._json({"error": "unknown run"}, 404)
                if parts[4] == "cancel":
                    job.cancel.set()
                    return self._json({"ok": True})
                if parts[4] == "apply":
                    return self._json(do_apply(job))
            if path.startswith("/api/bench/") and len(parts) == 5 and parts[4] == "cancel":
                job = JOBS.get(parts[3])
                if job:
                    job.cancel.set()
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON"}, 400)
        except Exception as exc:                            # noqa: BLE001
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)


def _list_results() -> List[Dict]:
    out = []
    if os.path.isdir(bench_mod.RESULTS_DIR):
        for fn in sorted(os.listdir(bench_mod.RESULTS_DIR), reverse=True):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(bench_mod.RESULTS_DIR, fn), encoding="utf-8") as fh:
                        d = json.load(fh)
                    out.append({"name": fn, "meta": d.get("meta", {}), "summary": d.get("summary", {})})
                except (OSError, ValueError):
                    continue
    return out


def _read_result(name: str) -> Dict:
    safe = os.path.basename(name)
    path = os.path.join(bench_mod.RESULTS_DIR, safe)
    if not safe.endswith(".json") or not os.path.isfile(path):
        raise ValueError("Unknown result file.")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _markdown_from_dict(rep: Dict) -> str:
    """Minimal Markdown export built from a report dict."""
    lines = [f"# Causelyx report - {rep['status']}", "", f"**Bug report:** {rep['bug_report']}",
             f"**Outcome:** {rep['message']}", ""]
    if rep.get("selected"):
        s = rep["selected"]
        lines.append(f"**Localized to:** `{s['file']}` `{s['qualname']}` (lines {s['start']}-{s['end']})")
    if rep.get("diff"):
        lines += ["", "```diff", rep["diff"], "```"]
    rc = rep.get("root_cause")
    if rc:
        lines += ["", f"## Root cause ({rc.get('category', '')})", rc.get("summary", ""),
                  "", f"**Why the test failed:** {rc.get('why_tests_failed', '')}",
                  f"**Prevention:** {rc.get('prevention', '')}"]
    lines.append(f"\nTokens: {rep.get('tokens_total', 0)} - Time: {rep.get('total_seconds', 0)}s")
    return "\n".join(lines) + "\n"


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    url = f"http://{host}:{port}"
    print(f"Causelyx dashboard running at {url}   (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        httpd.server_close()
        _cleanup_all()
