"""Compare unchanged historical labels with separately authored evidence-supported labels."""

import json
from pathlib import Path

from app.domain.pipeline import process
from evaluation.compare import score


def results():
    root = Path(__file__).parent
    original = json.loads((root / "cases.json").read_text(encoding="utf-8"))
    overrides = json.loads((root / "temporal_evidence_expectations.json").read_text(encoding="utf-8"))["overrides"]
    revised = [{**case, **{key: value for key, value in overrides.get(case["name"], {}).items()
                           if key in {"events", "visits"}}} for case in original]
    return {"original": score(original, process)[0],
            "evidence_supported": score(revised, process)[0],
            "note": "Only event/visit interpretations are revised; all frames and expected alerts are unchanged."}


if __name__ == "__main__":
    print(json.dumps(results(), indent=2))
