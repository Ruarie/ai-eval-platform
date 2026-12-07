"""合成试点走实际评测、报告落盘和人工统计，不连接平台。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from synthetic_pilot import run_demo


class SyntheticPilotTest(TestCase):
    @mock.patch("agent_eval.core.requests.Session", side_effect=AssertionError("合成试点不得联网"))
    def test_demo_distinguishes_checked_pair_from_partial_and_preserves_raw_report(self, http):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "pilot"
            run_demo(target)
            raw = json.loads((target / "results.json").read_text(encoding="utf-8"))
            reviewed = json.loads((target / "reviewed.json").read_text(encoding="utf-8"))
            summary = json.loads((target / "review-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(raw["meta"]["model_mode"], "离线合成演练")
            self.assertEqual([row["execution"] for row in raw["quality"]],
                             ["complete", "complete", "partial", "complete"])
            self.assertTrue(all(branch["covered"] is None for row in raw["quality"]
                                for branch in row["manual_review"]["branches"]))
            self.assertEqual([branch["covered"] for branch in reviewed["quality"][0]["manual_review"]["branches"]],
                             [True, False])
            self.assertEqual([row["missed_key_branches"] for row in summary], [1, 0, None, 1])
            self.assertEqual([row["edited_cases"] for row in summary], [1, 0, None, 1])
            self.assertEqual([row["added_cases"] for row in summary], [1, 0, None, 1])
            self.assertEqual([row["comparison"]["status"] for row in summary],
                             ["comparable", "comparable", "incomplete", "incomplete"])
            self.assertIsNone(summary[3]["comparison"]["missed_key_branches"])
            self.assertIn("合成", (target / "report.md").read_text(encoding="utf-8"))
        http.assert_not_called()

    def test_demo_refuses_to_overwrite_existing_directory(self):
        with TemporaryDirectory() as directory:
            target = Path(directory)
            report = target / "results.json"
            report.write_text("existing", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                run_demo(target)
            self.assertEqual(report.read_text(encoding="utf-8"), "existing")
