"""Small synchronous API around the deterministic pipeline."""

from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid
from collections import deque
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.models import Frame, Observation
from app.domain.pipeline import Rules, process
from app.ingest.scenarios import SCENARIO_DIR, load_scenario
from app.ingest.video import MANIFEST, ROOT, load_video_frames
from app.ingest.preprocessed import list_replays, load_replay
from app.inference.detector import HogPersonDetector, YoloXDetector
from app.persistence.store import ConflictError, Store, owner_from_token
from app.analyst.service import answer as analyst_answer, summarize as analyst_summarize

app = FastAPI(title="Drone Security Analyst API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"] +
                   [origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "").split(",") if origin.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["X-Session-Token", "Content-Type"])
store = Store()
_analyst_calls = {}
_analyst_lock = Lock()


def _limit_analyst(session: str):
    now = time.monotonic()
    with _analyst_lock:
        if len(_analyst_calls) > 1000:
            for key in list(_analyst_calls)[:200]:
                if not _analyst_calls[key] or now - _analyst_calls[key][-1] > 600:
                    del _analyst_calls[key]
        recent = _analyst_calls.setdefault(session, deque())
        while recent and now - recent[0] > 600:
            recent.popleft()
        if len(recent) >= 20:
            raise HTTPException(429, "Analyst request limit reached; retry in ten minutes")
        recent.append(now)


@app.middleware("http")
async def bound_body(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH"}:
        if int(request.headers.get("content-length", "0")) > 1_000_000:
            return JSONResponse(status_code=413, content={"error": "request_too_large", "detail": "1 MB limit"})
        body = await request.body()
        if len(body) > 1_000_000:
            return JSONResponse(status_code=413, content={"error": "request_too_large", "detail": "1 MB limit"})
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": "validation_error", "detail": str(exc)[:500]})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": "request_error", "detail": exc.detail})


def owner(x_session_token: str = Header(min_length=16, max_length=256)) -> str:
    return owner_from_token(x_session_token)


class ObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_type: Literal["person", "car", "truck", "bus", "motorcycle"]
    zone: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    activity: str = Field(min_length=1, max_length=64)
    entity_hint: str | None = Field(default=None, max_length=64)
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class FrameInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frame_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    timestamp_s: int = Field(ge=0, le=604800)
    description: str = Field(default="", max_length=500)
    telemetry: dict = Field(default_factory=dict)
    observations: list[ObservationInput] = Field(default_factory=list, max_length=25)
    visibility: Literal["clear", "occluded", "unknown"] = "unknown"

    @field_validator("telemetry")
    @classmethod
    def small_telemetry(cls, value):
        if len(json.dumps(value)) > 1024:
            raise ValueError("Telemetry exceeds 1 KB")
        return value


class CustomInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frames: list[FrameInput] = Field(min_length=1, max_length=200)


class StreamStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str = Field(pattern=r"^[A-Za-z0-9_]{1,64}$")


class VideoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(pattern=r"^[A-Za-z0-9_]+$", max_length=64)
    detector: Literal["none", "hog", "yolox"] = "none"
    sample_interval_s: int = Field(default=2, ge=1, le=10)


class AnalystTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=1000)


class AnalystQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=1000)
    history: list[AnalystTurn] = Field(default_factory=list, max_length=4)


def _run(frames: tuple[Frame, ...], session: str, source_type: str, source_name: str, model: str | None = None):
    fingerprint = json.dumps({"owner": session, "source_type": source_type, "source_name": source_name,
                              "model": model, "frames": [asdict(f) for f in frames],
                              "rules": asdict(Rules())}, sort_keys=True, default=str)
    run_id = hashlib.sha256(fingerprint.encode()).hexdigest()[:24]
    prior = store.get(run_id, session)
    if prior:
        return {"run_id": run_id, "status": prior["status"], "replayed": True}
    try:
        result = process(frames, run_id=run_id)
        store.save(session, source_type, source_name, frames, result, model_version=model)
    except (ValueError, ConflictError) as exc:
        if isinstance(exc, ValueError) and not isinstance(exc, ConflictError):
            store.fail(run_id, session, source_type, source_name, str(exc))
        raise HTTPException(409 if isinstance(exc, ConflictError) else 422,
                            {"run_id": run_id, "message": str(exc)}) from exc
    except (sqlite3.IntegrityError,) as exc:
        raise HTTPException(409, "Run ID conflict") from exc
    return {"run_id": run_id, "status": "completed", "replayed": False}


def _get(run_id: str, session: str):
    run = store.get(run_id, session)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


def _page(items: list, limit: int, offset: int):
    return {"total": len(items), "limit": limit, "offset": offset, "items": items[offset:offset + limit]}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        if store.database_url:
            store.initialize_postgres()
        with store.connect() as db:
            db.execute("SELECT 1")
        return {"status": "ready", "persistence": store.backend}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unavailable", "persistence": store.backend})


@app.get("/scenarios")
def scenarios():
    return {"items": sorted(p.stem for p in SCENARIO_DIR.glob("*.json"))}


@app.get("/videos")
def videos():
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"items": [{"name": name, "available": (ROOT / "videos" / item["file"]).is_file(),
                       "telemetry_provenance": item.get("telemetry", {}).get("kind", "unknown")}
                      for name, item in sources.items()],
            "yolox_available": (ROOT / "models" / "yolox_s_opencv.onnx").is_file()}


@app.get("/replays")
def replays():
    return {"items": list_replays()}


@app.post("/runs/replay/{name}")
def start_replay(name: str, session: str = Depends(owner)):
    try:
        sampled, package = load_replay(name)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Preprocessed replay unavailable") from exc
    return _run(sampled, session, "preprocessed_video", name, package["model_version"])


@app.post("/runs/scenario/{name}")
def start_scenario(name: str, session: str = Depends(owner)):
    if not name.replace("_", "").isalnum() or len(name) > 64:
        raise HTTPException(422, "Invalid scenario name")
    try:
        frames = load_scenario(name)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Scenario not found") from exc
    return _run(frames, session, "scenario", name)


@app.post("/runs/custom")
def start_custom(payload: CustomInput, session: str = Depends(owner)):
    frames = tuple(Frame(f.frame_id, f.timestamp_s, f.description, f.telemetry,
                         tuple(Observation(**o.model_dump()) for o in f.observations),
                         source="custom", visibility=f.visibility) for f in payload.frames)
    return _run(frames, session, "custom", "user_input")


@app.get("/stream-scenarios/{name}/frames")
def stream_scenario_frames(name: str):
    try:
        frames = load_scenario(name)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Stream scenario unavailable") from exc
    if len(frames) > 200:
        raise HTTPException(422, "Stream scenario exceeds 200 frames")
    return {"scenario": name, "frames": [{key: value for key, value in asdict(frame).items()
                                         if key in FrameInput.model_fields} for frame in frames]}


@app.post("/streams")
def create_stream(payload: StreamStart, session: str = Depends(owner)):
    try:
        frames = load_scenario(payload.scenario)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Stream scenario unavailable") from exc
    if len(frames) > 200:
        raise HTTPException(422, "Stream scenario exceeds 200 frames")
    run_id = uuid.uuid4().hex[:24]
    store.create_stream(run_id, session, payload.scenario)
    return {"run_id": run_id, "status": "processing", "total_frames": len(frames),
            "source_type": "simulated_stream", "source_name": payload.scenario}


@app.post("/streams/{run_id}/frames")
def stream_frame(run_id: str, payload: FrameInput, session: str = Depends(owner)):
    frame = Frame(payload.frame_id, payload.timestamp_s, payload.description, payload.telemetry,
                  tuple(Observation(**o.model_dump()) for o in payload.observations),
                  source="simulated_text", visibility=payload.visibility)
    started = time.perf_counter()
    try:
        update = store.append_stream(run_id, session, frame)
    except KeyError as exc:
        raise HTTPException(404, "Stream not found") from exc
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    result = update["result"] or {"frames": [], "events": [], "alerts": [], "tracks": []}
    return {"run_id": run_id, "status": "processing", "duplicate": update["duplicate"],
            "received_frames": len(result["frames"]), "new_events": update["new_events"],
            "new_alerts": update["new_alerts"], "entities": result["tracks"],
            "processing_ms": round((time.perf_counter() - started) * 1000, 2)}


@app.post("/streams/{run_id}/complete")
def complete_stream(run_id: str, session: str = Depends(owner)):
    try:
        return store.close_stream(run_id, session)
    except KeyError as exc:
        raise HTTPException(404, "Stream not found") from exc
    except (ConflictError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/streams/{run_id}/cancel")
def cancel_stream(run_id: str, session: str = Depends(owner)):
    try:
        return store.close_stream(run_id, session, cancelled=True)
    except KeyError as exc:
        raise HTTPException(404, "Stream not found") from exc
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/runs/video")
def start_video(payload: VideoInput, session: str = Depends(owner)):
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if payload.source not in sources:
        raise HTTPException(404, "Video source not found")
    try:
        frames = load_video_frames(payload.source, save_frames=payload.detector != "none",
                                   sample_interval_s=payload.sample_interval_s)
        if payload.detector == "hog":
            detector = HogPersonDetector()
        elif payload.detector == "yolox":
            detector = YoloXDetector(ROOT / "models" / "yolox_s_opencv.onnx",
                                     zones=sources[payload.source].get("zones", {}))
        else:
            detector = None
        if detector:
            frames = tuple(detector.detect(f) for f in frames)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Local video or checkpoint unavailable") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _run(frames, session, "local_video", payload.source, payload.detector)


@app.get("/runs/{run_id}")
def run_status(run_id: str, session: str = Depends(owner)):
    run = _get(run_id, session)
    return {key: value for key, value in run.items() if key != "result"}


@app.get("/runs/{run_id}/results")
def run_results(run_id: str, session: str = Depends(owner)):
    return _get(run_id, session)


@app.get("/runs/{run_id}/frames")
def frames(run_id: str, session: str = Depends(owner), start_s: int | None = Query(default=None, ge=0),
           end_s: int | None = Query(default=None, ge=0), object_type: str | None = Query(default=None, max_length=32),
           zone: str | None = Query(default=None, max_length=64), evidence_ref: str | None = Query(default=None, max_length=128),
           limit: int = Query(default=50, ge=1, le=200),
           offset: int = Query(default=0, ge=0)):
    run = _get(run_id, session)
    result = run["result"] or {}
    items = result.get("frames", [])
    if start_s is not None:
        items = [f for f in items if f["timestamp_s"] >= start_s]
    if end_s is not None:
        items = [f for f in items if f["timestamp_s"] <= end_s]
    if evidence_ref:
        items = [f for f in items if evidence_ref.lower() in f["evidence_ref"].lower()]
    if object_type or zone:
        with store.connect() as db:
            sql = "SELECT DISTINCT frame_id FROM observations WHERE run_id=?"
            params = [run_id]
            if object_type:
                sql += " AND object_type=?"; params.append(object_type)
            if zone:
                sql += " AND zone=?"; params.append(zone)
            found = {row[0] for row in db.execute(store._sql(sql), params)}
        items = [f for f in items if f["frame_id"] in found]
    return _page(items, limit, offset)


@app.get("/runs/{run_id}/frames/{frame_id}")
def frame_detail(run_id: str, frame_id: str, session: str = Depends(owner)):
    result = _get(run_id, session)["result"] or {}
    indexed = next((f for f in result.get("frames", []) if f["frame_id"] == frame_id), None)
    if indexed is None:
        raise HTTPException(404, "Frame not found")
    with store.connect() as db:
        row = db.execute(store._sql("SELECT telemetry FROM frames WHERE run_id=? AND frame_id=?"),
                         (run_id, frame_id)).fetchone()
        records = db.execute(store._sql("SELECT object_type,zone,activity,entity_hint,association_status,bbox,confidence FROM observations WHERE run_id=? AND frame_id=? ORDER BY ordinal"),
                             (run_id, frame_id)).fetchall()
    telemetry = row[0] if row else {}
    if isinstance(telemetry, str):
        telemetry = json.loads(telemetry)
    observations = []
    for item in records:
        box = item[5]
        if isinstance(box, str):
            box = json.loads(box)
        observations.append({"object_type": item[0], "zone": item[1], "activity": item[2],
                             "entity_hint": item[3], "association_status": item[4],
                             "bbox": box, "confidence": item[6]})
    replay_image = indexed.get("image_path") if indexed.get("source") == "preprocessed_video_detection" else None
    return {**indexed, "telemetry": telemetry, "observations": observations,
            "image_url": replay_image if replay_image and replay_image.startswith("/replay/") else None,
            "image_available": bool(indexed.get("image_path") and Path(indexed["image_path"]).is_file())}


@app.get("/runs/{run_id}/frames/{frame_id}/image")
def frame_image(run_id: str, frame_id: str, session: str = Depends(owner)):
    detail = frame_detail(run_id, frame_id, session)
    path = detail.get("image_path")
    if not path:
        raise HTTPException(404, "Image unavailable")
    resolved = Path(path).resolve()
    if not resolved.is_relative_to((ROOT / "videos").resolve()) or not resolved.is_file():
        raise HTTPException(404, "Image unavailable")
    return FileResponse(resolved, media_type="image/jpeg")


@app.get("/runs/{run_id}/events")
def events(run_id: str, session: str = Depends(owner), limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
    return _page((_get(run_id, session)["result"] or {}).get("events", []), limit, offset)


@app.get("/runs/{run_id}/entities")
def entities(run_id: str, session: str = Depends(owner), limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
    return _page((_get(run_id, session)["result"] or {}).get("tracks", []), limit, offset)


@app.get("/runs/{run_id}/entities/{entity_key}/visits")
def visits(run_id: str, entity_key: str, session: str = Depends(owner)):
    result = _get(run_id, session)["result"] or {}
    if entity_key not in {t["key"] for t in result.get("tracks", [])}:
        raise HTTPException(404, "Entity not found")
    return {"entity": entity_key, "events": [e for e in result["events"] if e["entity"] == entity_key]}


@app.get("/runs/{run_id}/alerts")
def alerts(run_id: str, session: str = Depends(owner), limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
    return _page((_get(run_id, session)["result"] or {}).get("alerts", []), limit, offset)


@app.get("/runs/{run_id}/alerts/{ordinal}/evidence")
def alert_evidence(run_id: str, ordinal: int, session: str = Depends(owner)):
    result = _get(run_id, session)["result"] or {}
    alerts_list = result.get("alerts", [])
    if ordinal < 0 or ordinal >= len(alerts_list):
        raise HTTPException(404, "Alert not found")
    alert = alerts_list[ordinal]
    cited = set(alert["evidence_frames"])
    return {"alert": alert, "frames": [f for f in result["frames"] if f["frame_id"] in cited]}


@app.get("/runs/{run_id}/summary")
def summary(run_id: str, session: str = Depends(owner)):
    result = _get(run_id, session)["result"] or {}
    return {"run_id": run_id, "frames": len(result.get("frames", [])), "entities": len(result.get("tracks", [])),
            "events": len(result.get("events", [])), "alerts": len(result.get("alerts", []))}


@app.post("/runs/{run_id}/analyst/ask")
def analyst_ask(run_id: str, payload: AnalystQuestion, session: str = Depends(owner)):
    run = _get(run_id, session)
    if run["status"] != "completed":
        raise HTTPException(409, "Analysis requires a completed run")
    _limit_analyst(session)
    def detail(frame_id):
        return frame_detail(run_id, frame_id, session)
    return analyst_answer(run, detail, payload.question, [t.model_dump() for t in payload.history])


@app.get("/runs/{run_id}/analyst/summary")
def analyst_summary(run_id: str, session: str = Depends(owner)):
    run = _get(run_id, session)
    if run["status"] != "completed":
        raise HTTPException(409, "Analysis requires a completed run")
    return analyst_summarize(run, lambda frame_id: frame_detail(run_id, frame_id, session))


@app.get("/evaluation")
def evaluation():
    from evaluation.compare import fair_stateless, score, stateless
    from evaluation.report import investigation_report
    path = Path(__file__).resolve().parents[2] / "evaluation" / "cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    naive, naive_failures = score(cases, stateless)
    fair, fair_failures = score(cases, fair_stateless)
    stateful, stateful_failures = score(cases, process)
    return {"scenario_cases": len(cases),
            "naive": naive, "naive_failures": naive_failures,
            "fair_stateless": fair, "fair_failures": fair_failures,
            "stateful": stateful, "stateful_failures": stateful_failures,
            "video": json.loads((path.parent / "video_metrics.json").read_text(encoding="utf-8")),
            "investigation": investigation_report(path.parent),
            "scale": json.loads((path.parent / "scale_results.json").read_text(encoding="utf-8"))}
