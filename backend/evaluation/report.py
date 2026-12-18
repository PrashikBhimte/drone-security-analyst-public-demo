"""Aggregate recorded investigation measurements and independent manual ratings."""

import json
from collections import Counter
from pathlib import Path
import statistics


def investigation_report(directory: Path = Path(__file__).parent):
    data = json.loads((directory / "investigation_results.json").read_text(encoding="utf-8"))
    review = json.loads((directory / "investigation_review.json").read_text(encoding="utf-8"))
    methods = {}
    for method in ("full_context", "tools", "fallback"):
        rows = [case[method] for case in data["cases"]]
        ratings = [review["ratings"][case["id"]][method] for case in data["cases"]]
        methods[method] = {"grades": dict(Counter(r[0] for r in ratings)),
                           "citation_grades": dict(Counter(r[1] for r in ratings)),
                           "provider_answers": sum(row["mode"] == "provider" for row in rows),
                           "fallback_answers": sum(row["mode"] == "deterministic_fallback" for row in rows),
                           "unsupported_claim_cases": review["unsupported_claim_cases"][method],
                           "median_latency_s": round(statistics.median(row["latency_s"] for row in rows), 3),
                           "tool_calls": sum(len(row["tool_calls"]) for row in rows),
                           "input_tokens_reported": sum(row.get("input_tokens") or 0 for row in rows),
                           "output_tokens_reported": sum(row.get("output_tokens") or 0 for row in rows),
                           "token_calls_reported": sum(row.get("token_calls_reported", 0) for row in rows)}
    return {"question_count": len(data["cases"]), "model": data["model"], "methods": methods,
            "cases": [{"id": case["id"], "question": case["question"], "expected": case["expected"],
                       "ratings": {method: {"grade": review["ratings"][case["id"]][method][0],
                                             "citation_grade": review["ratings"][case["id"]][method][1],
                                             "note": review["ratings"][case["id"]][method][2]}
                                   for method in methods}} for case in data["cases"]],
            "review_method": review["review_method"]}
