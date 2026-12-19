"""Read-only diagnostics for incomplete and failed workspaces."""
from pathlib import Path
import tempfile
import unittest

from workspace_status import snapshot


class StatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.stage = self.root/'tests-2'
        logs = self.stage/'logs'
        logs.mkdir(parents=True)
        self.log = logs/'samples.jsonl'
        self.start = '{"step":"samples","command":["example"]}\n'

    def row(self):
        row, = snapshot(self.root)
        self.assertEqual(row['stage'], self.stage.name)
        return row

    def test_partial_writes_and_retries(self):
        for text in ('', self.start, self.start+'{"sta'):
            self.log.write_text(text)
            self.assertEqual(self.row()['outstanding'], {'samples':'unfinished'})
        self.log.write_text(self.start+'{"status":"complete","exit":0}\n')
        self.assertEqual(self.row()['status'], 'unfinished')
        (self.stage/'receipt.json').write_text('untrusted')
        self.assertEqual(self.row()['status'], 'receipt present, unverified')
        (self.stage/'failure.json').touch()
        self.assertEqual(self.row()['status'], 'failed or damaged')

    def test_invalid_or_failed(self):
        for text in ('bad data\n{}\n', self.start+'{"status":"complete","exit":1}\n',
                     self.start+'{"status":"interrupted"}\n',self.start+'{"status":"failed"}\n'):
            self.log.write_text(text)
            self.assertEqual(self.row()['status'], 'failed or damaged')

    def test_indirect_stage(self):
        (self.root/'tests').symlink_to(self.stage, target_is_directory=True)
        with self.assertRaises(ValueError):
            snapshot(self.root)
