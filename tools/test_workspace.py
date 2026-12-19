"""Failure isolation and integrity checks using only disposable local directories."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import workspace as ws
import workspace_core as core


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root/'core'
        self.runner = core.Runner(self.folder)
        self.file = self.folder/'result'
        self.file.write_bytes(b'original')
        self.pin = core.seal(self.folder, dict(kind='core', environment={'compilers':[]}))

    def verify(self):
        return core.validate(self.folder, self.pin, 'core')

    def test_pin_and_kind(self):
        self.assertFalse(self.verify()['release_authorized'])
        with self.assertRaises(ValueError):
            core.validate(self.folder, '0'*64, 'core')
        with self.assertRaises(ValueError):
            core.validate(self.folder, self.pin, 'product')
        receipt = self.folder/'receipt.json'
        receipt.write_bytes(receipt.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            self.verify()

    def test_changed_missing_extra(self):
        self.file.write_bytes(b'modified')
        with self.assertRaises(ValueError):
            self.verify()
        self.file.unlink()
        with self.assertRaises(ValueError):
            self.verify()
        self.file.write_bytes(b'original')
        (self.folder/'extra').write_bytes(b'')
        with self.assertRaises(ValueError):
            self.verify()

    def test_links(self):
        other = self.root/'other'
        self.file.rename(other)
        self.file.symlink_to(other)
        with self.assertRaises(ValueError):
            self.verify()
        self.file.unlink()
        os.link(other, self.file)
        with self.assertRaises(ValueError):
            self.verify()
        other.unlink()
        self.verify()
        (self.folder/'linked').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.verify()

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            core.Runner(self.folder)
        with self.assertRaises(FileExistsError):
            core.seal(self.folder, dict(kind='core'))
        self.verify()

    def test_lock(self):
        with ws.exclusive(self.root):
            with self.assertRaises(BlockingIOError), ws.exclusive(self.root):
                self.fail('second writer')
        self.root.chmod(0o755)
        with self.assertRaises(ValueError), ws.exclusive(self.root):
            self.fail('insecure workspace')

    def test_interrupted(self):
        stage = core.Runner(self.root/'tests')
        with patch.object(core.subprocess, 'run', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            stage.command('example', sys.executable)
        ledger = (stage.folder/'logs/example.jsonl').read_text().splitlines()
        self.assertEqual(json.loads(ledger[-1])['status'], 'interrupted')
        self.assertFalse((stage.folder/'receipt.json').exists())

    def test_recover_and_verify_ancestry(self):
        def fail(command, *args):
            command('failed', sys.executable, '-c', 'raise SystemExit(7)')

        def verify(folder, pin):
            return core.validate(folder, pin, 'core')

        with patch.object(ws, 'verify_core', verify), patch.object(ws, 'preflight', return_value={'compilers':[]}), \
             patch.dict(ws.STEPS, measure=fail):
            with self.assertRaisesRegex(ValueError, 'failed'):
                ws.advance(self.folder, self.pin, 'product')
            failed = self.root/'measure'
            self.assertEqual(ws.read(failed/'failure.json')['pin'], self.pin)
            log = failed/'logs/failed.jsonl'
            rows = log.read_text().splitlines()
            self.assertEqual(len(rows), 2)
            self.assertEqual(json.loads(rows[-1])['exit'], 7)
            self.assertFalse((failed/'receipt.json').exists())
            self.assertFalse((self.root/'tests').exists())
            ws.STEPS['measure'] = lambda *args: {}
            new, pin = ws.advance(self.folder, self.pin, 'measure')
            self.assertEqual(new.name, 'measure-2')
            self.assertEqual(log.read_text().splitlines(), rows)
            ws.chain(new, pin)
            self.file.write_bytes(b'changed parent')
            with self.assertRaises(ValueError):
                ws.chain(new, pin)

    def test_archive_never_resumes_from_foreign_sources(self):
        # Archive inspection must validate the actual files, without invoking
        # any program in the archived tree or refreshing from current sources.
        root = self.root/'core-2'
        root.mkdir()
        for name in ('first','second'):
            (root/name).mkdir()
            (root/name/'review.json').write_text('{"source":"source-pin"}')
        pin = core.seal(root, dict(kind='core', source='source-pin', reviews=['one','two'],
                                   comparison={'matching_files':3}))
        with patch.object(ws.offline_review,'verify') as source, \
             patch.object(ws.offline_review,'compare',return_value={'matching_files':3}), \
             patch.object(ws,'verify_core',side_effect=ValueError('source mismatch')), \
             patch.object(ws.subprocess,'run',side_effect=AssertionError('must not execute')):
            ws.chain(root,pin,archived=True)
            source.assert_called_once_with(root/'source','source-pin')
            with self.assertRaisesRegex(ValueError,'source mismatch'):
                ws.advance(root,pin,'measure')
            (root/'extra').touch()
            with self.assertRaisesRegex(ValueError,'inventory'):
                ws.chain(root,pin,archived=True)

    def test_invalid_parent(self):
        dest = self.root/'product'
        dest.mkdir()
        for name in ('../tests', 'core', '/tests', 'tests-0'):
            pin = core.seal(dest, dict(kind='product', parent={'name':name,'pin':self.pin},
                                       inputs=ws.inputs('product')))
            with self.assertRaisesRegex(ValueError, 'stage order'):
                ws.chain(dest, pin)
            (dest/'receipt.json').unlink()


if __name__ == '__main__':
    unittest.main()
