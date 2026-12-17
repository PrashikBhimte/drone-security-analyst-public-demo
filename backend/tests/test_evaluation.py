import json
import unittest
from pathlib import Path

from app.domain.pipeline import process
from evaluation.compare import score, stateless


class EvaluationTests(unittest.TestCase):
    def test_fixture_is_independent_and_context_improves_alerts(self):
        cases = json.loads((Path(__file__).resolve().parents[1] / "evaluation" / "cases.json").read_text())
        baseline, _ = score(cases, stateless)
        stateful, _ = score(cases, process)
        self.assertEqual(baseline["object_total"], stateful["object_total"])
        self.assertEqual(stateful["visits_absolute_error"], 1)  # Long occlusion is unresolved.
        self.assertGreater(baseline["visits_absolute_error"], stateful["visits_absolute_error"])
        self.assertEqual(stateful["false_alerts"], 0)
        self.assertGreater(baseline["false_alerts"], 0)


if __name__ == "__main__":
    unittest.main()
