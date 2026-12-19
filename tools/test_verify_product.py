"""Reject mixed local evidence and a portable page carrying host measurements."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import verify_product as check


class PrivatePageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.measure, self.product = root/'m', root/'p'
        (self.measure/'replay-cost').mkdir(parents=True)
        self.product.mkdir()
        self.pin = '1'*64
        cost = {'generated': True}
        (self.measure/'replay-cost/report.json').write_bytes(check.io.encode(cost))
        paths = {}
        for kind, scope in check.REPORT_SCOPES.items():
            payload = dict(kind=kind, schema=1, scope=scope)
            if kind == 'hardware':
                payload.update(cost=cost, cost_receipt_sha256=self.pin)
            raw = json.dumps(payload)
            data = json.dumps(dict(payload=raw,sha256=hashlib.sha256(raw.encode()).hexdigest()))
            paths[kind] = self.product/(kind+'.json')
            paths[kind].write_text(data)
            if kind in ('hardware', 'native'):
                (self.measure/(kind+'.json')).write_text(data)
        (self.product/check.workspace.HTML).write_text(check.bundle(paths))
        portable = {k: paths[k] for k in ('study', 'portfolio')}
        (self.product/'portable.html').write_text(check.bundle(portable))

    def test_reconstruction_and_host_exclusion(self):
        check.pages(self.product, self.measure, self.pin)
        (self.product/'portable.html').write_bytes((self.product/check.workspace.HTML).read_bytes())
        with self.assertRaisesRegex(ValueError, 'regeneration'):
            check.pages(self.product, self.measure, self.pin)

    def test_wrong_pin_or_payload(self):
        with self.assertRaisesRegex(ValueError, 'embedded cost'):
            check.pages(self.product, self.measure, '2'*64)
        (self.measure/'replay-cost/report.json').write_bytes(check.io.encode({'generated':1}))
        with self.assertRaisesRegex(ValueError, 'embedded cost'):
            check.pages(self.product, self.measure, self.pin)

    def test_replaced_measurement(self):
        (self.product/'native.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'different measurement'):
            check.pages(self.product, self.measure, self.pin)

    def test_local_markers(self):
        for content in (b'/Users/me', b'/home/me', b'file:///data', b'-----BEGIN PRIVATE KEY-----'):
            with self.assertRaisesRegex(ValueError, 'local path or key'):
                check.check_markers(content, 'test')


if __name__ == '__main__':
    unittest.main()
