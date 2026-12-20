import os, sys, tempfile, unittest, tarfile, subprocess, time
from pathlib import Path
from unittest.mock import patch
import server, fast, bundle


class Hardening(unittest.TestCase):
    def test_positions(self):
        v=dict(kind='replay',days=['08'],symbols=['AAPL'],focus='AAPL',
               start=34500,length=5,at=1,after=0)
        with patch.object(server,'issued',{('08',('AAPL',),34500,5,0):2}):
            server.check_view(v)
            for edit in (dict(at=3),dict(after=999999999),dict(start=35999),
                         dict(symbols=['FAKE'],focus='FAKE')):
                with self.assertRaises(ValueError):
                    server.check_view(dict(v,**edit))

    def test_native(self):
        def run(code,**opts):
            return fast.read_native([sys.executable,'-c',code],b'',**opts)
        self.assertEqual(run('print(42)'),(0,b'42\n'))
        with self.assertRaises(ValueError):run('print("X"*1000)',limit=100)
        with self.assertRaises(TimeoutError):run('import time;time.sleep(12)',seconds=.15)
        with patch.object(fast.client,'disconnected',lambda:True,create=True):
            start=time.monotonic()
            with self.assertRaises(ConnectionAbortedError):run('import time;time.sleep(12)')
            self.assertLess(time.monotonic()-start,2)

    def test_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp).resolve()
            (p/'query').write_bytes(b'fixture')
            (p/'unlisted.json').write_text('private')
            (p/'release.json').write_text('{"query":"'+bundle.digest(p/'query')+'"}')
            with patch.object(bundle,'base',p),patch.object(bundle,'files',['query']),patch.object(bundle,'verify'):
                dest=bundle.package(p/'new'/'nested')
                with tarfile.open(dest/'TickTangle.tar.gz') as archive:
                    self.assertEqual(archive.getnames(),['query','release.json'])
                (p/'query').rename(p/'original')
                (p/'query').symlink_to(p/'original')
                with self.assertRaises(ValueError):bundle.package(p/'new')
                (p/'alias').symlink_to(p/'new')
                with self.assertRaises(ValueError):bundle.package(p/'alias')

if __name__=='__main__':unittest.main()
