from pathlib import Path
from io import StringIO
import unittest
from qualify_pairs import qualify


class PairChecks(unittest.TestCase):
    def test_reject(self):
        text = (Path(__file__).resolve().parents[1]/'docs/native_development_pairs.csv').read_text()
        qualify(StringIO(text))
        for bad in (text.replace(',ok,',',ring_full,',1), text.replace('2592','1',1),
                    text.replace('2304','0',1), text.replace('aligned','staggered',1),
                    text.replace(',0,2,B,',',0,2,A,',1), text.rsplit('\n',2)[0]):
            with self.assertRaises(ValueError):
                qualify(StringIO(bad))
