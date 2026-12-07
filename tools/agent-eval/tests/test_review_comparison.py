"""从实际命令行校验配对资格与人工指标，不连接平台。"""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from synthetic_pilot import run_demo


class ReviewComparisonTest(TestCase):
    def test_partial_peer_keeps_individual_facts_out_of_comparison(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "pilot"
            run_demo(target)
            path = target / "reviewed.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            review = data["quality"][3]["manual_review"]
            for branch in review["branches"]:
                branch["covered"] = False
            for candidate in review["candidates"]:
                candidate.update(source_supported=True, decision="edited")
            review["added_cases"] = 1
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-B", "-m", "agent_eval.review", str(path)],
                capture_output=True, text=True, encoding="utf-8", check=True,
            )
            rows = json.loads(completed.stdout)
            self.assertEqual(rows[3]["missed_key_branches"], 2)
            self.assertEqual(rows[3]["edited_cases"], 1)
            self.assertEqual(rows[3]["added_cases"], 1)
            for row in rows[2:]:
                self.assertEqual(row["comparison"]["status"], "incomplete")
                for metric in ("missed_key_branches", "unsupported_cases", "edited_cases", "added_cases"):
                    self.assertIsNone(row["comparison"][metric])
            for index, expected in ((0, 1), (1, 0)):
                self.assertEqual(rows[index]["comparison"]["status"], "comparable")
                self.assertEqual(rows[index]["comparison"]["missed_key_branches"], expected)

    def test_incomplete_review_and_mismatched_source_are_not_comparable(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "pilot"
            run_demo(target)
            path = target / "reviewed.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["quality"][1]["manual_review"]["branches"][0]["covered"] = None
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            def read():
                result = subprocess.run([sys.executable, "-B", "-m", "agent_eval.review", str(path)],
                                        capture_output=True, text=True, encoding="utf-8", check=True)
                return json.loads(result.stdout)
            rows = read()
            self.assertIsNone(rows[0]["comparison"]["missed_key_branches"])
            self.assertIsNone(rows[1]["comparison"]["missed_key_branches"])
            self.assertEqual(rows[0]["comparison"]["edited_cases"], 1)
            data["quality"][1]["source_sha256"] = "different"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            rows = read()
            self.assertEqual(rows[0]["comparison"]["status"], "invalid_pair")
            self.assertIsNone(rows[0]["comparison"]["edited_cases"])

    def test_duplicate_or_unpaired_job_cannot_be_compared(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "pilot"
            run_demo(target)
            path = target / "reviewed.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["quality"].append(dict(data["quality"][0]))
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run([sys.executable, "-B", "-m", "agent_eval.review", str(path)],
                                       capture_output=True, text=True, encoding="utf-8", check=True)
            rows = json.loads(completed.stdout)
            self.assertEqual(rows[0]["comparison"]["status"], "invalid_pair")
            self.assertIsNone(rows[1]["comparison"]["edited_cases"])

    def test_missing_review_rows_and_failed_side_cannot_make_complete_comparison(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "pilot"
            run_demo(target)
            path = target / "reviewed.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            for row in data["quality"][:2]:
                row["manual_review"]["branches"].pop()
            data["quality"][1]["manual_review"]["candidates"].pop()
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            def read():
                result = subprocess.run([sys.executable, "-B", "-m", "agent_eval.review", str(path)],
                                        capture_output=True, text=True, encoding="utf-8", check=True)
                return json.loads(result.stdout)
            rows = read()
            self.assertIsNone(rows[0]["missed_key_branches"])
            self.assertIsNone(rows[1]["edited_cases"])
            self.assertIsNone(rows[0]["comparison"]["missed_key_branches"])
            self.assertIsNone(rows[0]["comparison"]["edited_cases"])
            data["quality"][1]["execution"] = "execute"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(read()[0]["comparison"]["status"], "incomplete")
