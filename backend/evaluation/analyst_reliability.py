"""Repeat fixed investigation questions without altering the original evaluation artifacts."""

import json
import time
from pathlib import Path

from app.analyst.provider import GeminiProvider
from app.analyst.service import answer, summarize
from app.persistence.store import load_local_env
from evaluation.investigation import CASES, runs


HELD_OUT = [
    {"id": "held_video_zero", "run": "video",
     "question": "How many rule alerts are in this walking clip, and does zero prove nothing happened?",
     "expected": "Zero recorded alerts; sampled predictions cannot prove no incident."},
    {"id": "held_confirmed_exit", "run": "guided",
     "question": "What evidence confirms the vehicle exited before returning?",
     "expected": "Authored exit activity at d3 confirms exit; return at d5 starts visit two."},
    {"id": "held_occlusion", "run": "occlusion",
     "question": "Was the person continuously visible throughout the long gap?",
     "expected": "No; the gap leaves continuous presence uncertain."},
]


def main():
    load_local_env()
    provider = GeminiProvider()
    all_runs = runs()
    records = []
    for index, case in enumerate(CASES + HELD_OUT):
        if index:
            time.sleep(15)  # Keep this evaluation below the provider's short-window quota.
        run, details = all_runs[case["run"]]
        before = len(provider.usage)
        started = time.perf_counter()
        value = answer(run, lambda frame_id: details[frame_id], case["question"],
                       case.get("history", []), provider=provider)
        usage = provider.usage[before:]
        row = {"id": case["id"], "expected": case["expected"],
               "mode": value["mode"], "answer": value["answer"],
               "citations": value["citations"], "uncertainty": value.get("uncertainty"),
               "fallback_reason": value.get("fallback_reason"),
               "tool_trace": value["tool_trace"],
               "latency_s": round(time.perf_counter() - started, 3),
               "input_tokens": sum(u.get("promptTokenCount", 0) for u in usage) if usage else None,
               "output_tokens": sum(u.get("candidatesTokenCount", 0) for u in usage) if usage else None,
               "token_calls_reported": len(usage)}
        records.append(row)
        print(row["id"], row["mode"], row["fallback_reason"], row["latency_s"], flush=True)
    time.sleep(15)
    run, details = all_runs["guided"]
    before = len(provider.usage)
    started = time.perf_counter()
    summary = summarize(run, lambda frame_id: details[frame_id], provider=provider)
    usage = provider.usage[before:]
    summary_record = {**summary, "latency_s": round(time.perf_counter() - started, 3),
                      "input_tokens": sum(u.get("promptTokenCount", 0) for u in usage) if usage else None,
                      "output_tokens": sum(u.get("candidatesTokenCount", 0) for u in usage) if usage else None}
    target = Path(__file__).with_name("analyst_reliability_results.json")
    target.write_text(json.dumps({"method": "Original nine cases plus three independently specified held-out facts; manual review required",
                                  "model": provider.model, "cases": records,
                                  "guided_summary": summary_record}, indent=2), encoding="utf-8")
    print("summary", summary_record["mode"], flush=True)


if __name__ == "__main__":
    main()
