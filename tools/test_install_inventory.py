import unittest
from check_install_inventory import compare, study
from datetime import date

class InventoryCheck(unittest.TestCase):
    def test_bindings(self):
        entries={d:dict(provider='example',authorization='local test',source_id=d,
                        file=date.fromisoformat(d).strftime('S%m%d%y-v50.txt.gz'),
                        sha256=f'{i:064x}',stream_sha256=f'{i+20:064x}')
                 for i,d in enumerate(study.DEV+study.TEST)}
        sources={d[-2:]:dict(r) for d,r in entries.items()}
        manifest=dict(schema=1,scope='nasdaq_v1',sessions=entries)
        compare(manifest,sources)
        for key,value in [('authorization',''),('authorization','different'),('source_id','different'),('provider','other'),('sha256','f'*64),
                          ('source_id',study.DEV[1]),('stream_sha256','e'*64)]:
            saved=entries[study.DEV[0]][key]
            entries[study.DEV[0]][key]=value
            with self.assertRaises(ValueError):compare(manifest,sources)
            entries[study.DEV[0]][key]=saved
