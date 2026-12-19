import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import control_center as c


class ControlTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.out=self.root/'results'
        self.out.mkdir(mode=0o700)
        self.app=c.Center(self.out,self.root)
        self.day=c.study.DEV[0]
        self.path=self.root/c.name(self.day)
        self.data=gzip.compress(b'example',mtime=0)
        self.path.write_bytes(self.data)
        for mock in (patch.dict(c.SIZES,{self.day:len(self.data)}),patch.object(c,'resources',return_value={})):
            mock.start()
            self.addCleanup(mock.stop)

    def test_cache_and_replacement(self):
        row=self.app.inspect()[0]
        self.assertEqual(row['state'],'Verified')
        self.assertEqual(row['stream_sha256'],hashlib.sha256(b'example').hexdigest())
        with patch.object(c,'scan',side_effect=AssertionError('cache miss')):
            self.app.inspect()
        self.path.write_bytes(self.data[:-1]+b'x')
        self.assertEqual(self.app.inspect()[0]['state'],'Failed')
        self.assertEqual(json.loads((self.out/'inventory.draft.json').read_bytes())['sessions'],{})

    def test_interruption_recovery(self):
        with self.assertRaises(KeyboardInterrupt):
            self.app.attempt('Integrity',self.day,c.stamp(self.path),lambda:(_ for _ in ()).throw(KeyboardInterrupt()))
        journal=next(self.app.journal.glob('*.json'))
        r=json.loads(journal.read_bytes())
        c.save(journal,dict(r,status='Running'))
        retry=c.Center(self.out,self.root)
        self.assertEqual(retry.records[journal.stem]['status'],'Interrupted')
        self.assertEqual(retry.inspect()[0]['state'],'Verified')
        self.assertEqual(len(retry.records),2)

    def test_partial_and_link(self):
        self.path.write_bytes(self.data[:-1])
        self.assertEqual(self.app.inspect()[0]['state'],'Incomplete')
        self.path.unlink()
        self.path.symlink_to(self.out/'index.html')
        self.assertEqual(self.app.inspect()[0]['state'],'Rejected')
        self.assertFalse(self.app.records)

    def test_expansion_and_storage_bounds(self):
        with self.assertRaisesRegex(ValueError,'Expansion'):
            c.scan(self.path,len(self.data),lambda *_:None,limit=2)
        with self.assertRaisesRegex(ValueError,'Disk reserve'):
            c.supervise(self.app,self.path,None,self.out,{},False,10**30,1024)

    def test_duplicate_and_held_out(self):
        day=c.study.DEV[1]
        with patch.dict(c.SIZES,{day:len(self.data)}):
            (self.root/c.name(day)).write_bytes(gzip.compress(b'example',mtime=1))
            self.assertEqual([r['state'] for r in self.app.inspect()[:2]],['Duplicate']*2)
        with self.assertRaisesRegex(ValueError,'Held-out'):
            c.authorize(self.root,c.study.TEST[0],None,None,[])

    def test_authorization_and_digest(self):
        rows=self.app.inspect()
        draft=self.out/'inventory.draft.json'
        def authorize(pin):
            return c.authorize(self.root,self.day,draft,pin,rows)
        with self.assertRaisesRegex(ValueError,'provenance'):
            authorize(c.study.sha(draft))
        manifest=json.loads(draft.read_bytes())
        entry=manifest['sessions'][self.day]
        entry.update(authorization='fake-unit-test',source_id='fixture')
        c.save(draft,manifest)
        with self.assertRaisesRegex(ValueError,'changed'):
            authorize('0'*64)
        self.assertEqual(authorize(c.study.sha(draft))[0],self.path)
        entry['stream_sha256']='a'*64
        c.save(draft,manifest)
        with self.assertRaisesRegex(ValueError,'match'):
            authorize(c.study.sha(draft))

    def test_lock(self):
        with c.locked(self.out):
            with self.assertRaises(BlockingIOError),c.locked(self.out):
                self.fail('concurrent writer')
