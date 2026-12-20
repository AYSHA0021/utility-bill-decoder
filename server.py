"""Web app: python server.py  ->  http://127.0.0.1:8000"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import cache, llm
from app.answer import answer_questions, summarise
from app.checker import check_outputs
from app.config import ROOT, settings
from app.extract import extract_bill
from app.facts import STANDARD_CALCS, build_variables, run_calcs
from app.imaging import ImageError
from app.pipeline import IMAGE_EXTS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("server")

app = FastAPI(title="Utility Bill Decoder")
WEB = ROOT / "web"
SAMPLE_DIRS = [ROOT / "samples", ROOT / "test" / "bills", ROOT / "data" / "test" / "bills"]
MAX_UPLOAD = 12 * 1024 * 1024

# --------------------------------------------------------------------------- #
# Session store: keeps the image + extraction so follow-up questions are cheap.
# --------------------------------------------------------------------------- #
_sessions: OrderedDict[str, dict[str, Any]] = OrderedDict()
_lock = threading.Lock()


def _save_session(raw: bytes, result: dict[str, Any]) -> str:
    sid = uuid.uuid4().hex[:12]
    with _lock:
        _sessions[sid] = {"raw": raw, "result": result}
        while len(_sessions) > 40:
            _sessions.popitem(last=False)
    return sid


def _session(sid: str) -> dict[str, Any]:
    with _lock:
        s = _sessions.get(sid)
    if not s:
        raise HTTPException(404, "This bill is no longer in memory. Decode it again.")
    return s


def _ensure_config() -> None:
    try:
        settings.check()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.exception_handler(llm.LLMError)
async def _llm_error(_req: Any, exc: llm.LLMError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"The AI model call failed: {exc}"})


# --------------------------------------------------------------------------- #
# Pages and config
# --------------------------------------------------------------------------- #
@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/api/config")
def config() -> dict[str, Any]:
    try:
        settings.check()
        problem = None
    except ValueError as exc:
        problem = str(exc)
    return {"provider": settings.provider, "model": settings.model, "problem": problem,
            "verify_pass": settings.verify_pass}


@app.get("/api/branding")
def branding() -> dict[str, Any]:
    """Logo is picked up automatically from web/brand/logo.(svg|png|jpg|jpeg|webp)."""
    import os

    logo = next((f"/static/brand/{p.name}" for ext in ("svg", "png", "jpg", "jpeg", "webp")
                 for p in [WEB / "brand" / f"logo.{ext}"] if p.exists()), None)
    return {"name": os.getenv("APP_NAME", "Bill Decoder"), "logo": logo}


@app.get("/api/batch/presets")
def batch_presets() -> list[dict[str, Any]]:
    presets = [
        {"id": "test", "label": "Competition test data", "bills_dir": "test/bills", "csv_dir": "test/csv",
         "out_dir": "output", "ready": (ROOT / "test" / "bills").is_dir() and (ROOT / "test" / "csv").is_dir()},
        {"id": "practice", "label": "Practice (training bills)", "bills_dir": "samples", "csv_dir": "practice/csv",
         "out_dir": "practice_output", "ready": (ROOT / "practice" / "csv").is_dir()},
    ]
    return presets


@app.get("/api/samples")
def samples() -> list[dict[str, str]]:
    found = []
    for d in SAMPLE_DIRS:
        if d.exists():
            for p in sorted(d.iterdir()):
                if p.suffix.lower() in IMAGE_EXTS:
                    found.append({"name": p.stem, "file": p.name, "group": d.parent.name if d.name == "bills" else d.name})
    return found


def _sample_path(file: str) -> Path:
    for d in SAMPLE_DIRS:
        p = (d / file).resolve()
        if p.parent == d.resolve() and p.exists():
            return p
    raise HTTPException(404, "Sample not found.")


@app.get("/api/samples/{file}")
def sample_image(file: str) -> FileResponse:
    return FileResponse(_sample_path(file))


# --------------------------------------------------------------------------- #
# Decode one bill
# --------------------------------------------------------------------------- #
@app.post("/api/extract")
async def extract(file: UploadFile | None = File(None), sample: str | None = Form(None),
                  fresh: bool = Form(False)) -> dict[str, Any]:
    _ensure_config()
    if file is not None:
        raw = await file.read()
        name = Path(file.filename or "upload").stem
    elif sample:
        p = _sample_path(sample)
        raw, name = p.read_bytes(), p.stem
    else:
        raise HTTPException(400, "Upload a bill image or choose a sample.")
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "The image is larger than 12 MB. Use a smaller photo or screenshot.")
    try:
        result = extract_bill(raw, name=name, use_cache=not fresh)
    except ImageError as exc:
        raise HTTPException(400, str(exc)) from exc
    variables = build_variables(result)
    result["standard"] = run_calcs(STANDARD_CALCS, variables)
    result["session_id"] = _save_session(raw, result)
    return result


class AskBody(BaseModel):
    session_id: str
    question: str = Field(min_length=2, max_length=600)


@app.post("/api/ask")
def ask(body: AskBody) -> dict[str, Any]:
    _ensure_config()
    s = _session(body.session_id)
    started = time.monotonic()
    out = answer_questions(s["result"], [("ASK1", body.question.strip())], s["raw"])
    return {"answer": out["answers"]["ASK1"], "calculations": out["calculations"].get("ASK1", []),
            "seconds": round(time.monotonic() - started, 1)}


class SummaryBody(BaseModel):
    session_id: str
    language: str = "English"


@app.post("/api/summary")
def summary(body: SummaryBody) -> dict[str, Any]:
    _ensure_config()
    lang = "Urdu (in Urdu script)" if body.language.lower().startswith("ur") else "English"
    return summarise(_session(body.session_id)["result"], lang)


# --------------------------------------------------------------------------- #
# Batch run (fills the competition CSVs) with live progress
# --------------------------------------------------------------------------- #
_batch: dict[str, Any] = {"running": False, "events": [], "summary": None, "problems": [], "out": None}


class BatchBody(BaseModel):
    bills_dir: str
    csv_dir: str | None = None
    out_dir: str = "output"


@app.post("/api/batch")
def start_batch(body: BatchBody) -> dict[str, Any]:
    _ensure_config()
    from app.pipeline import run_batch

    if _batch["running"]:
        raise HTTPException(409, "A batch run is already in progress.")
    bills = (ROOT / body.bills_dir).resolve() if not Path(body.bills_dir).is_absolute() else Path(body.bills_dir)
    if not bills.is_dir():
        raise HTTPException(400, f"Bills folder not found: {bills}")
    csv_dir = None
    if body.csv_dir:
        csv_dir = (ROOT / body.csv_dir).resolve() if not Path(body.csv_dir).is_absolute() else Path(body.csv_dir)
        if not csv_dir.is_dir():
            raise HTTPException(400, f"CSV folder not found: {csv_dir}")
    out = (ROOT / body.out_dir).resolve() if not Path(body.out_dir).is_absolute() else Path(body.out_dir)

    _batch.update(running=True, events=[], summary=None, problems=[], out=str(out))

    def progress(event: str, data: dict[str, Any]) -> None:
        _batch["events"].append({"t": time.time(), "event": event, **data})

    def job() -> None:
        try:
            summary = run_batch(bills, csv_dir, out, progress)
            _batch["summary"] = summary
            _batch["problems"] = check_outputs(out, csv_dir) if summary.get("level2_csv") else []
        except Exception as exc:  # noqa: BLE001
            log.exception("batch failed")
            _batch["events"].append({"t": time.time(), "event": "error", "message": str(exc)})
        finally:
            _batch["running"] = False

    threading.Thread(target=job, daemon=True).start()
    return {"started": True}


@app.get("/api/batch/status")
def batch_status() -> dict[str, Any]:
    return {k: _batch[k] for k in ("running", "events", "summary", "problems")}


@app.get("/api/batch/download/{name}")
def batch_download(name: str) -> FileResponse:
    if name not in ("level1.csv", "level2.csv") or not _batch.get("out"):
        raise HTTPException(404, "No output yet.")
    p = Path(_batch["out"]) / name
    if not p.exists():
        raise HTTPException(404, "File not created yet.")
    return FileResponse(p, filename=name, media_type="text/csv")


@app.post("/api/cache/clear")
def clear_cache() -> dict[str, int]:
    return {"removed": cache.clear()}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
