import gzip
import json
import sys
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import offline_review as review


class OfflineReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root/"source"
        files = {}
        for name in ("CMakeLists.txt", "README.md", "tools/offline_review.py", "protocol_v1.txt"):
            path = self.source/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
            files[name] = review.sha(path.read_bytes())
        data = review.encode(dict(scope="synthetic_source", schema=1, base_commit="f"*40, files=files))
        self.pin = review.sha(data)
        (self.source/"SOURCE_MANIFEST.json").write_bytes(data)

    def test_synthetic_archive_header_is_portable(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tests/integration"), *sys.path]):
            from replay_fixture import synthetic_gzip
        raw = synthetic_gzip(b"synthetic archive")
        self.assertEqual(raw[:10], bytes.fromhex("1f8b08000000000002ff"))
        self.assertEqual(gzip.decompress(raw), b"synthetic archive")

    def test_preflight_rejects_contamination_before_running(self):
        with patch.object(review.subprocess, "run") as launch:
            with self.assertRaisesRegex(ValueError, "pin"):
                review.run(self.source, "0"*64, self.root/"wrong")
            (self.source/"extra").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                review.run(self.source, self.pin, self.root/"extra")
            (self.source/"extra").unlink()
            path = self.source/"README.md"
            path.write_text("changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                review.run(self.source, self.pin, self.root/"edited")
            path.unlink()
            path.symlink_to("CMakeLists.txt")
            with self.assertRaisesRegex(ValueError, "indirect"):
                review.run(self.source, self.pin, self.root/"linked")
            launch.assert_not_called()

    def test_failure_retains_log_and_never_produces_receipt(self):
        out = self.root/"out"
        with patch.object(review.subprocess, "run") as process:
            process.return_value.returncode = 23
            with self.assertRaisesRegex(ValueError, "configure"):
                review.run(self.source, self.pin, out)
        self.assertFalse((out/"review.json").exists())
        self.assertEqual(json.loads((out/"steps.jsonl").read_text().splitlines()[1])["exit"], 23)
        with self.assertRaises(FileExistsError):
            review.run(self.source, self.pin, out)

    def test_comparison_requires_intact_steps_sources_and_outputs(self):
        a, b = self.root/"a", self.root/"b"

        def fake_run(command, cwd, stdout, **kwargs):
            if "python/analysis/study_capacity.py" in command:
                sample = cwd/"sizing"
                if "--verify-pin" in command:
                    self.assertEqual(command[-1],json.loads((sample/"capacity.json").read_bytes())["report_sha256"])
                    stdout.write((command[-1]+"\n").encode())
                else:
                    sample.mkdir()
                    (sample/"development.tsv").write_bytes(b"test receipt")
                    body = {"file_sha256":review.sha(b"test receipt")}
                    pin = review.sha(json.dumps(body,separators=(",",":")).encode())
                    (sample/"capacity.json").write_bytes(review.encode(dict(body,report_sha256=pin)))
                    stdout.write((pin+"\n").encode())
            else:
                stdout.write(b"Ran 3 tests in 0s")
            if command[0] == "cmake" and "--build" in command:
                for name in ("build/replay_rows", "build/native_timing", "build/warsaw_quote_replay",
                             *review.outputs()):
                    (cwd/name).parent.mkdir(parents=True, exist_ok=True)
                    (cwd/name).write_text(name)
            return review.subprocess.CompletedProcess(command, 0)
        with patch.object(review.platform, "platform", return_value="test"), patch.object(review.subprocess, "run", fake_run):
            pin = review.run(self.source, self.pin, a)
        shutil.copytree(a, b)
        self.assertEqual(review.compare(a, b, [pin, pin])["matching_files"], len(set(review.outputs())))
        with self.assertRaisesRegex(ValueError, "distinct"):
            review.compare(a, a, [pin, pin])
        for name in ("tree/README.md", "tree/build/replay_rows", "tree/"+next(review.outputs()),
                     "steps.jsonl", "ctest.log", "review.json", "tree/sizing/development.tsv",
                     "tree/sizing/capacity.json", "tree/pilot-run/freeze/lock.json",
                     "tree/pilot-run/first/paired.csv", "tree/pilot-run/first/versions.csv.gz",
                     "tree/pilot-run/first/removals.csv", "verify-sizing.log", "capacity.log"):
            path = b/name
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            with self.assertRaises(ValueError):
                review.compare(a, b, [pin, pin])
            path.write_bytes(before)
