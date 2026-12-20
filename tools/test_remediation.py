import errno
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import control_center


class WriteRecovery(unittest.TestCase):
    def test_disk_full(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'state'
            target.write_bytes(b'old')
            for operation in ('fsync', 'replace'):
                with patch.object(control_center.os, operation,
                                  side_effect=OSError(errno.ENOSPC, 'bounded fault')):
                    with self.assertRaises(OSError):
                        control_center.atomic(target, b'new')
                self.assertEqual(target.read_bytes(), b'old')
                self.assertEqual(list(target.parent.iterdir()), [target])
            control_center.atomic(target, b'new')
            self.assertEqual(target.read_bytes(), b'new')


class ArchiveProvenance(unittest.TestCase):
    def test_archive_scope(self):
        from study import source_revision
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            marker = root/'ARCHIVE_REVISION'
            for bad in (None, '$Format:%H$', 'abc', 'X'*40):
                if bad is not None:
                    marker.write_text(bad)
                with self.assertRaises(ValueError):
                    source_revision(root, 'synthetic')
            marker.write_text('a'*40)
            self.assertEqual(source_revision(root,'synthetic'),('a'*40,'docs/analysis_protocol_v1.md'))
            with self.assertRaises(ValueError):
                source_revision(root, 'nasdaq_v1')
            (root/'SOURCE_MANIFEST.json').write_text('{}')
            with self.assertRaises(ValueError):
                source_revision(root, 'synthetic')


class NativeGate(unittest.TestCase):
    def test_invalid_diagnostics_survive(self):
        import json
        import subprocess
        from qualify_native import run
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for program in ('native_development_pairs','native_timing'):
                (root/program).write_bytes(b'fixture')
            out = root/'attempt'
            with patch('qualify_native.subprocess.run',return_value=subprocess.CompletedProcess([],0)), \
                 patch('qualify_native.assess',side_effect=AssertionError('bad arithmetic')):
                self.assertFalse(run(root,out))
            self.assertEqual(len(list(out.glob('*.json'))),2)
            for file in out.glob('*.json'):
                self.assertFalse(json.loads(file.read_text())['eligible'])

    def test_preserve_failures(self):
        import subprocess
        from qualify_native import run
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for program in ('native_development_pairs','native_timing'):
                (root/program).write_bytes(b'fixture')
            out = root/'attempt'
            with patch('qualify_native.subprocess.run',side_effect=subprocess.TimeoutExpired('x',1)) as mocked:
                self.assertFalse(run(root,out))
                self.assertEqual(mocked.call_count,2)
            self.assertEqual(len(list(out.glob('*.json'))),2)
            with self.assertRaises(FileExistsError):
                run(root,out)


if __name__ == '__main__':
    unittest.main()
