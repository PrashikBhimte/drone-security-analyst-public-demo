"""Run-scoped storage. PostgreSQL is durable; SQLite is a local-only fallback."""

import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import contextmanager

from app.domain.models import Frame

ROOT = Path(__file__).resolve().parents[3]


def load_local_env(path: Path = ROOT / "backend" / ".env") -> None:
    """Load only simple backend KEY=value secrets; process environment wins."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in {"DATABASE_URL", "LLM_API_KEY", "LLM_MODEL", "FRONTEND_ORIGINS"} and key not in os.environ:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            if value:
                os.environ[key] = value


load_local_env()


class ConflictError(ValueError):
    pass


class Store:
    def __init__(self, database_url: str | None = None, sqlite_path: str | None = None):
        self.database_url = database_url if database_url is not None else os.getenv("DATABASE_URL")
        self.sqlite_path = sqlite_path or os.getenv("LOCAL_DB_PATH", str(ROOT / "local.db"))
        self.backend = "supabase_postgres" if self.database_url else "local_sqlite"
        if self.database_url:
            self.initialize_postgres()
        else:
            self._init_sqlite()

    @contextmanager
    def connect(self):
        if self.database_url:
            import psycopg
            with psycopg.connect(self.database_url) as db:
                yield db
        else:
            db = sqlite3.connect(self.sqlite_path)
            try:
                with db:
                    db.execute("PRAGMA foreign_keys=ON")
                    yield db
            finally:
                db.close()

    def _init_sqlite(self):
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, status TEXT NOT NULL,
              source_type TEXT NOT NULL, source_name TEXT NOT NULL, metadata TEXT NOT NULL, rule_version TEXT NOT NULL,
              config_version TEXT NOT NULL, model_version TEXT, error TEXT, result TEXT);
            CREATE INDEX IF NOT EXISTS runs_owner ON runs(owner_id);
            CREATE TABLE IF NOT EXISTS frames(run_id TEXT NOT NULL REFERENCES runs(run_id), frame_id TEXT NOT NULL,
              timestamp_s INTEGER NOT NULL, source TEXT NOT NULL, visibility TEXT NOT NULL, description TEXT NOT NULL,
              image_path TEXT, telemetry TEXT NOT NULL, telemetry_status TEXT NOT NULL, evidence_ref TEXT NOT NULL,
              PRIMARY KEY(run_id,frame_id), UNIQUE(run_id,evidence_ref));
            CREATE INDEX IF NOT EXISTS frames_time ON frames(run_id,timestamp_s);
            CREATE TABLE IF NOT EXISTS observations(run_id TEXT NOT NULL,frame_id TEXT NOT NULL,ordinal INTEGER NOT NULL,
              object_type TEXT NOT NULL,zone TEXT NOT NULL,activity TEXT NOT NULL,entity_hint TEXT,association_status TEXT NOT NULL,
              bbox TEXT,confidence REAL,PRIMARY KEY(run_id,frame_id,ordinal),
              FOREIGN KEY(run_id,frame_id) REFERENCES frames(run_id,frame_id));
            CREATE INDEX IF NOT EXISTS observations_object ON observations(run_id,object_type);
            CREATE INDEX IF NOT EXISTS observations_zone ON observations(run_id,zone);
            CREATE TABLE IF NOT EXISTS entities(run_id TEXT NOT NULL,entity_key TEXT NOT NULL,payload TEXT NOT NULL,
              PRIMARY KEY(run_id,entity_key));
            CREATE TABLE IF NOT EXISTS events(run_id TEXT NOT NULL,ordinal INTEGER NOT NULL,timestamp_s INTEGER NOT NULL,
              entity_key TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,ordinal));
            CREATE TABLE IF NOT EXISTS alerts(run_id TEXT NOT NULL,ordinal INTEGER NOT NULL,timestamp_s INTEGER NOT NULL,
              rule_id TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,ordinal));
            CREATE TABLE IF NOT EXISTS evidence_refs(run_id TEXT NOT NULL,kind TEXT NOT NULL,item_ordinal INTEGER NOT NULL,
              frame_id TEXT NOT NULL,evidence_ref TEXT NOT NULL,PRIMARY KEY(run_id,kind,item_ordinal,frame_id),
              FOREIGN KEY(run_id,frame_id) REFERENCES frames(run_id,frame_id));
            """)

    def initialize_postgres(self):
        if not self.database_url:
            return
        with self.connect() as db:
            db.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))

    def _sql(self, sql):
        return sql.replace("?", "%s") if self.database_url else sql

    def get(self, run_id: str, owner_id: str):
        with self.connect() as db:
            row = db.execute(self._sql("SELECT status,source_type,source_name,error,result FROM runs WHERE run_id=? AND owner_id=?"),
                             (run_id, owner_id)).fetchone()
        if row is None:
            return None
        result = row[4]
        if isinstance(result, str):
            result = json.loads(result)
        return {"run_id": run_id, "status": row[0], "source_type": row[1], "source_name": row[2],
                "error": row[3], "result": result}

    def fail(self, run_id: str, owner_id: str, source_type: str, source_name: str, error: str,
             *, rule_version: str = "v2", config_version: str = "v1"):
        with self.connect() as db:
            if self.database_url:
                db.execute(self._sql("INSERT INTO runs(run_id,owner_id,status,source_type,source_name,rule_version,config_version,error) VALUES(?,?,?,?,?,?,?,?)"),
                           (run_id, owner_id, "failed", source_type, source_name, rule_version, config_version, error[:300]))
            else:
                db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (run_id, owner_id, "failed", source_type, source_name, "{}", rule_version,
                            config_version, None, error[:300], None))

    def save(self, owner_id: str, source_type: str, source_name: str, frames: tuple[Frame, ...], result: dict,
             *, model_version: str | None = None, rule_version: str = "v2", config_version: str = "v1"):
        run_id = result["run_id"]
        existing = self.get(run_id, owner_id)
        if existing:
            if existing["status"] == "completed" and existing["result"] == result:
                return existing
            raise ConflictError("Run ID already exists with different content or state")
        with self.connect() as db:
            if self.database_url:
                db.execute(self._sql("INSERT INTO runs(run_id,owner_id,status,source_type,source_name,source_metadata,rule_version,config_version,model_version) VALUES(?,?,?,?,?,?,?,?,?)"),
                           (run_id, owner_id, "processing", source_type, source_name, json.dumps({"frame_count": len(frames)}), rule_version, config_version, model_version))
            else:
                db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (run_id, owner_id, "processing", source_type, source_name,
                            json.dumps({"frame_count": len(frames)}), rule_version, config_version, model_version, None, None))
            for frame, indexed in zip(dict((f.frame_id, f) for f in frames).values(), result["frames"]):
                db.execute(self._sql("INSERT INTO frames(run_id,frame_id,timestamp_s,source,visibility,description,image_path,telemetry,telemetry_status,evidence_ref) VALUES(?,?,?,?,?,?,?,?,?,?)"),
                           (run_id, frame.frame_id, frame.timestamp_s, frame.source, frame.visibility, frame.description,
                            frame.image_path, json.dumps(frame.telemetry), indexed["telemetry_status"], indexed["evidence_ref"]))
                for ordinal, obs in enumerate(frame.observations):
                    db.execute(self._sql("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)"),
                               (run_id, frame.frame_id, ordinal, obs.object_type, obs.zone, obs.activity,
                                obs.entity_hint, "authored_hint" if obs.entity_hint else "uncertain_association",
                                json.dumps(obs.bbox) if obs.bbox else None, obs.confidence))
            for entity in result["tracks"]:
                if self.database_url:
                    db.execute(self._sql("INSERT INTO entities VALUES(?,?,?,?,?,?,?,?)"),
                               (run_id, entity["key"], entity["object_type"], entity["identity_certain"],
                                entity["visit_count"], entity["state"], entity["active"], entity["last_frame"]))
                else:
                    db.execute("INSERT INTO entities VALUES(?,?,?)", (run_id, entity["key"], json.dumps(entity)))
            for kind, table in (("event", "events"), ("alert", "alerts")):
                for ordinal, item in enumerate(result[table]):
                    if self.database_url:
                        if kind == "event":
                            db.execute(self._sql("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?)"),
                                       (run_id, ordinal, item["type"], item["entity"], item["zone"], item["visit_no"],
                                        item["timestamp_s"], item["evidence_status"], json.dumps(item)))
                        else:
                            db.execute(self._sql("INSERT INTO alerts VALUES(?,?,?,?,?,?,?,?)"),
                                       (run_id, ordinal, item["rule_id"], item["rule_version"], item["severity"],
                                        item["timestamp_s"], item["evidence_status"], json.dumps(item)))
                    else:
                        db.execute(f"INSERT INTO {table} VALUES(?,?,?,?,?)",
                                   (run_id, ordinal, item["timestamp_s"], item.get("entity", item.get("rule_id")), json.dumps(item)))
                    for frame_id in item["evidence_frames"]:
                        db.execute(self._sql("INSERT INTO evidence_refs VALUES(?,?,?,?,?)"),
                                   (run_id, kind, ordinal, frame_id, f"{run_id}/{frame_id}"))
            if self.database_url:
                db.execute(self._sql("UPDATE runs SET status='completed',result=?,completed_at=now() WHERE run_id=?"),
                           (json.dumps(result), run_id))
            else:
                db.execute("UPDATE runs SET status='completed',result=? WHERE run_id=?", (json.dumps(result), run_id))
        return self.get(run_id, owner_id)


def owner_from_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
