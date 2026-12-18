"""Bounded read-only retrieval over a single authorized run."""

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from app.ingest.preprocessed import list_replays


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=10, ge=1, le=20)
    offset: int = Field(default=0, ge=0, le=200)


class FrameSearch(Page):
    start_s: int | None = Field(default=None, ge=0)
    end_s: int | None = Field(default=None, ge=0)
    object_type: str | None = Field(default=None, pattern=r"^(person|car|truck|bus|motorcycle)$")
    zone: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    evidence_status: str | None = Field(default=None, pattern=r"^(confirmed|inferred|uncertain)$")


class EntityQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_key: str = Field(min_length=1, max_length=80)


class AlertQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ordinal: int = Field(ge=0, le=200)


SCHEMAS = {
    "search_frames": FrameSearch, "get_entity_history": EntityQuery,
    "get_events": Page, "get_alerts": Page, "explain_alert": AlertQuery,
    "get_run_summary": Empty, "get_run_metadata": Empty,
    "get_visit_summary": Empty, "get_alert_summary": Empty,
}

DESCRIPTIONS = {
    "search_frames": "Find run frames by time, object class, zone and evidence status. Returns at most 20 with observations.",
    "get_entity_history": "Get an entity track and its visit/event history for this run.",
    "get_events": "Get ordered temporal events for this run.",
    "get_alerts": "Get deterministic rule alerts for this run.",
    "explain_alert": "Get one deterministic alert and its supporting frames.",
    "get_run_summary": "Get counts and high-level run facts.",
    "get_run_metadata": "Get source type, source name, status and provenance.",
    "get_visit_summary": "Authoritative visit counts per track, identity certainty, and entry evidence. Missing detections alone do not prove exits or new visits.",
    "get_alert_summary": "Authoritative alert counts and rule outcomes with alert ordinals and evidence frame IDs. Zero alerts does not prove no incident.",
}


def declarations():
    integer = {"type": "integer"}
    props = {
        "search_frames": {"limit": integer, "offset": integer, "start_s": integer, "end_s": integer,
                          "object_type": {"type": "string", "enum": ["person", "car", "truck", "bus", "motorcycle"]},
                          "zone": {"type": "string"}, "evidence_status": {"type": "string", "enum": ["confirmed", "inferred", "uncertain"]}},
        "get_entity_history": {"entity_key": {"type": "string"}},
        "get_events": {"limit": integer, "offset": integer},
        "get_alerts": {"limit": integer, "offset": integer},
        "explain_alert": {"ordinal": integer},
        "get_run_summary": {}, "get_run_metadata": {}, "get_visit_summary": {}, "get_alert_summary": {},
    }
    return [{"name": name, "description": DESCRIPTIONS[name],
             "parameters": {"type": "object", "properties": props[name],
                            **({"required": ["entity_key"]} if name == "get_entity_history" else
                               {"required": ["ordinal"]} if name == "explain_alert" else {})}}
            for name in SCHEMAS]


class RunTools:
    def __init__(self, run: dict, frame_detail):
        self.run = run
        self.result = run.get("result") or {}
        self.frame_detail = frame_detail

    def call(self, name: str, args: dict):
        if name not in SCHEMAS:
            raise ValueError("Unknown read-only tool")
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be an object")
        try:
            arg = SCHEMAS[name].model_validate(args)
        except ValidationError as exc:
            raise ValueError("Invalid or unbounded tool arguments") from exc
        frames = self.result.get("frames", [])
        events = self.result.get("events", [])
        alerts = self.result.get("alerts", [])
        tracks = self.result.get("tracks", [])
        if name == "get_run_metadata":
            replay = next((item for item in list_replays() if self.run.get("source_type") == "preprocessed_video"
                           and item["name"] == self.run.get("source_name")), None)
            return {**{key: self.run.get(key) for key in ("run_id", "status", "source_type", "source_name")},
                    "replay_source": replay,
                    "assumptions": "Scenario frames and entity hints are authored; video zones are image-space demonstration assumptions; telemetry provenance is per frame.",
                    "limitations": "Generic detections do not establish personal identity, vehicle ownership, intent or continuous live monitoring."}
        if name == "get_run_summary":
            return {"frames": len(frames), "entities": len(tracks), "events": len(events), "alerts": len(alerts),
                    "source_type": self.run.get("source_type"), "source_name": self.run.get("source_name")}
        if name == "get_visit_summary":
            return {"tracks": [{"entity_key": t["key"], "object_type": t["object_type"],
                     "visit_count": t["visit_count"], "identity_certain": t.get("identity_certain", False),
                     "state": t.get("state"), "entry_frames": [e["evidence_frames"][-1] for e in events
                     if e.get("entity") == t["key"] and e.get("type") == "entered" and e.get("evidence_frames")][:20]}
                     for t in tracks[:20]], "note": "Authored hints support scenario continuity; uncertain video associations do not confirm personal identity or a return."}
        if name == "get_alert_summary":
            return {"count": len(alerts), "alerts": [{"ordinal": i, "rule_id": a["rule_id"],
                    "severity": a["severity"], "timestamp_s": a["timestamp_s"],
                    "evidence_frames": a["evidence_frames"], "evidence_status": a.get("evidence_status")}
                    for i, a in enumerate(alerts[:20])],
                    "note": "No recorded rule alert does not establish that no real-world incident occurred."}
        if name == "get_entity_history":
            track = next((t for t in tracks if t["key"] == arg.entity_key), None)
            observed = []
            if track:
                for frame in frames:
                    matched = [o for o in self.frame_detail(frame["frame_id"])["observations"]
                               if o.get("entity_hint") == arg.entity_key]
                    if matched:
                        observed.append({"frame_id": frame["frame_id"], "timestamp_s": frame["timestamp_s"],
                                         "observations": matched[:5]})
            return {"track": track, "events": [e for e in events if e["entity"] == arg.entity_key][:20],
                    "observations": observed[:20], "association_note": "Observations without a matching authored hint cannot be assigned to this entity with certainty."}
        if name == "explain_alert":
            if arg.ordinal >= len(alerts):
                return {"alert": None, "frames": []}
            alert = alerts[arg.ordinal]
            cited = set(alert["evidence_frames"])
            return {"alert": alert, "frames": [f for f in frames if f["frame_id"] in cited][:20]}
        if name in {"get_events", "get_alerts"}:
            items = events if name == "get_events" else alerts
            return {"total": len(items), "items": items[arg.offset:arg.offset + arg.limit]}
        if arg.start_s is not None and arg.end_s is not None and arg.start_s > arg.end_s:
            raise ValueError("start_s must be no later than end_s")
        items = [f for f in frames if (arg.start_s is None or f["timestamp_s"] >= arg.start_s)
                 and (arg.end_s is None or f["timestamp_s"] <= arg.end_s)]
        if arg.evidence_status:
            cited = {id for e in events + alerts if e.get("evidence_status") == arg.evidence_status
                     for id in e.get("evidence_frames", [])}
            items = [f for f in items if f["frame_id"] in cited]
        if arg.object_type or arg.zone:
            items = [f for f in items if any((not arg.object_type or o["object_type"] == arg.object_type)
                     and (not arg.zone or o["zone"] == arg.zone)
                     for o in self.frame_detail(f["frame_id"])["observations"])]
        page = items[arg.offset:arg.offset + arg.limit]
        return {"total": len(items), "items": [{"frame_id": f["frame_id"], "timestamp_s": f["timestamp_s"],
                                                 "source": f["source"], "description": f.get("description", "")[:200],
                                                 "visibility": f.get("visibility"), "evidence_ref": f["evidence_ref"],
                                                 "observations": self.frame_detail(f["frame_id"])["observations"][:10]}
                                                for f in page]}
