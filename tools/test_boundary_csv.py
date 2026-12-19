"""Offline CSV verification using an artificial clock edge and a failed trial."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_boundary_csv as csv
from offline_review import encode, sha


class TimelineCSVTest(unittest.TestCase):
    def setUp(self):
        trial = dict(arm=1, pair=2, prefix_ms=2, position=1, status='ok')
        second = dict(trial, prefix_ms=4, position=0, status='ring_full')
        group = dict(epsilon_ns=2, trials=[second,trial])
        run = dict(pin='a'*64, report=dict(cases=dict(edge=group)),
                   traces=dict(edge=[None,dict(clocks=[[0,1,1,3]]*672)]))
        self.data = dict(kind='boundary', scope='synthetic_boundary', schema=1, runs=[run],
                         history=dict(edge=[[i,4,-1] for i in range(1344)]))
        self.selection = ('edge',1,2,0)

    def test_selection_and_failure(self):
        raw = csv.reconstruct(self.data,*self.selection)
        self.assertEqual(csv.verify(self.data,raw,*self.selection)['rows'],673)
        lines = raw.decode().splitlines()
        self.assertEqual(lines[1], 'a'*64+',edge,1,2,1,2,ok,0,672,4,1,-1,0,1,1,3,Preparing')
        self.assertEqual(lines[-1], 'a'*64+',edge,1,2,0,4,ring_full,0'+','*9)
        for changed in (raw[:-1],raw.replace(b'Preparing',b'In service',1),raw+raw,
                        raw.replace(b'672,4,1',b'672,4,0',1),raw.replace(b'ring_full',b'ok')):
            with self.assertRaises(ValueError):
                csv.verify(self.data,changed,*self.selection)
        for selection in [('edge',1,2,1),('edge',1,2,4),('edge',0,2,0)]:
            with self.assertRaises(ValueError):
                csv.verify(self.data,raw,*selection)

    def test_matching_payload_required(self):
        payload = encode(self.data)
        pin = sha(payload)
        with TemporaryDirectory() as temp:
            file = Path(temp).resolve()/'report.json'
            file.write_bytes(encode(dict(payload=payload.decode(),sha256=pin)))
            self.assertEqual(csv.load(file,pin), self.data)
            with self.assertRaises(ValueError):
                csv.load(file,'0'*64)
            file.write_bytes(encode(dict(payload=payload.decode()+' ',sha256=pin)))
            with self.assertRaises(ValueError):
                csv.load(file,pin)
