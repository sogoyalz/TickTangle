"""Exercise interruption, failed attempts, writer exclusion and evidence pins."""
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import rehearse_evidence as runner


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.build = Path(tmp.name)
        self.out = self.build/"output"
        self.calls = []
        for name in ("native_probe_matrix", "native_clock_probe", "replay_rows"):
            exe = self.build/name
            exe.write_bytes(b"test")
            exe.chmod(0o700)
        for key, value in (("launch", self.launch), ("bundle", lambda reports: str(sorted(reports))),
                           ("project", lambda name, folder: dict(verified=True, schedules=[dict(status="withheld")]))):
            mocked = patch.object(runner, key, value)
            mocked.start()
            self.addCleanup(mocked.stop)
        self.fault = None

    def launch(self, name, build, folder, lock):
        self.calls.append(folder.name)
        folder.mkdir()
        (folder/"data").write_bytes(b"trial")
        folder.with_suffix(".log").write_bytes(b"attempt")
        if name == "study" and self.fault:
            if self.fault == "interrupt":
                raise KeyboardInterrupt
            return 1
        return 0

    def resume(self):
        return runner.run(self.build, self.out, resume=True)

    def test_retry(self):
        self.fault = "interrupt"
        with self.assertRaises(KeyboardInterrupt):
            runner.run(self.build, self.out)
        self.fault = "failure"
        self.assertEqual(self.resume(), 1)
        self.fault = None
        self.assertEqual(self.resume(), 0)
        journal = (self.out/"journal.json").read_bytes()
        history = json.loads(json.loads(journal)["payload"])["history"]
        self.assertEqual([row["status"] for row in history],
                         ["complete", "interrupted", "failed", "complete"])
        self.assertEqual((self.out/"study/data").read_bytes(), b"trial")
        self.assertEqual((self.out/"study-002.log").read_bytes(), b"attempt")
        self.assertTrue((self.out/"study-002.diagnostic.json").is_file())
        self.assertEqual(self.resume(), 0)
        self.assertEqual((self.out/"journal.json").read_bytes(), journal)
        self.assertEqual(self.calls, ["native", "study", "study-002", "study-003"])

    def test_refuse_changed_bytes(self):
        self.assertEqual(runner.run(self.build, self.out), 0)
        for name in ("native/data", "study.log", "native.json", "study.json",
                     "TickTangle.html", "attempts.json", "journal.json", "../replay_rows"):
            with self.subTest(name=name):
                path = self.out/name
                original = path.read_bytes()
                path.write_bytes(original+b"!")
                with self.assertRaises(ValueError):
                    self.resume()
                path.write_bytes(original)
        self.assertEqual(self.calls, ["native", "study"])

    def test_mutation_before_packaging(self):
        def change(reports):
            (self.out/"native/data").write_bytes(b"changed")
            return "invalid"
        with patch.object(runner, "bundle", change), self.assertRaisesRegex(ValueError, "native evidence"):
            runner.run(self.build, self.out)
        self.assertFalse((self.out/"TickTangle.html").exists())

    def test_busy(self):
        self.assertEqual(runner.run(self.build, self.out), 0)
        with (self.out/".run.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "active"):
                self.resume()


if __name__ == "__main__":
    unittest.main()
