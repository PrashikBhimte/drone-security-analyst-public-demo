"""Local SQLite/CPU scaling probe; excludes cloud/network and model inference."""

import json
from pathlib import Path
import statistics
import tempfile
import time

from app.domain.models import Frame, Observation
from app.domain.pipeline import process
from app.persistence.store import Store


def measure(size):
    frames = tuple(Frame(f"bench_{i}", i, "benchmark sample", {},
                         (Observation("person", "yard", "present", f"p_{i}"),) if i % 10 == 0 else ())
                   for i in range(size))
    with tempfile.TemporaryDirectory() as temp:
        store = Store(database_url="", sqlite_path=str(Path(temp) / "benchmark.db"))
        start = time.perf_counter()
        result = process(frames, run_id=f"benchmark_{size}")
        process_s = time.perf_counter() - start
        start = time.perf_counter()
        store.save("benchmark-owner", "scenario", "synthetic_benchmark", frames, result)
        persist_s = time.perf_counter() - start
        with store.connect() as db:
            queries = [
                ("time", "SELECT frame_id FROM frames WHERE run_id=? AND timestamp_s BETWEEN ? AND ? ORDER BY timestamp_s LIMIT 50",
                 (result["run_id"], size // 2, size // 2 + 50)),
                ("object_zone", "SELECT f.frame_id FROM frames f JOIN observations o ON o.run_id=f.run_id AND o.frame_id=f.frame_id WHERE f.run_id=? AND o.object_type=? AND o.zone=? ORDER BY f.timestamp_s LIMIT 50",
                 (result["run_id"], "person", "yard")),
            ]
            latencies = {}
            counts = {}
            for name, sql, params in queries:
                samples = []
                for _ in range(100):
                    start = time.perf_counter()
                    rows = db.execute(sql, params).fetchall()
                    samples.append((time.perf_counter() - start) * 1000)
                latencies[name] = round(statistics.median(samples), 4)
                counts[name] = len(rows)
        return {"frames": size, "observations": size // 10, "process_s": round(process_s, 4),
                "persist_s": round(persist_s, 4), "query_median_ms": latencies, "query_result_counts": counts}


if __name__ == "__main__":
    output = {"environment": "local CPU and SQLite; no decoder, detector, PostgreSQL, network or cold start",
              "repetitions_per_query": 100, "results": [measure(n) for n in (100, 500, 2000)]}
    target = Path(__file__).parent / "scale_results.json"
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))
